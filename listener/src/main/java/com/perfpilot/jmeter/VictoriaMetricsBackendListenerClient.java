package com.perfpilot.jmeter;

import org.apache.jmeter.config.Arguments;
import org.apache.jmeter.samplers.SampleResult;
import org.apache.jmeter.threads.JMeterContextService;
import org.apache.jmeter.visualizers.backend.AbstractBackendListenerClient;
import org.apache.jmeter.visualizers.backend.BackendListenerContext;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;

/**
 * 将 JMeter 采样结果按 1 秒窗口聚合后写入 VictoriaMetrics。
 *
 * <p>设计要点：
 * 1. 只保留 run_id/scenario/sampler/thread_group/env 五个标签，避免高基数；
 * 2. sampler 默认做数字归一化，可通过白名单进一步收敛；
 * 3. 聚合指标用于 TPS/平均 RT/错误率，原始样本用于 P95；
 * 4. 写入使用 InfluxDB line protocol，VictoriaMetrics 原生兼容。
 */
public class VictoriaMetricsBackendListenerClient extends AbstractBackendListenerClient {

    private static final String DEFAULT_URL = "http://localhost:8428";
    private static final int RAW_QUEUE_LIMIT = 50_000;

    private String baseUrl;
    private String runId;
    private String scenario;
    private String env;
    private boolean rawSamples;
    private boolean normalizeSampler;
    private List<String> whitelist;
    private long flushIntervalMs;

    private HttpClient httpClient;
    private ScheduledExecutorService scheduler;
    private volatile boolean running;

    private final AtomicReference<ConcurrentHashMap<String, Bucket>> buckets =
            new AtomicReference<>(new ConcurrentHashMap<>());
    private final ConcurrentLinkedQueue<String> rawLines = new ConcurrentLinkedQueue<>();
    private final AtomicLong sampleSequence = new AtomicLong();

    @Override
    public void setupTest(BackendListenerContext context) throws Exception {
        baseUrl = trimTrailingSlash(context.getParameter("url", DEFAULT_URL));
        runId = context.getParameter("runId", "");
        if (runId == null || runId.isBlank()) {
            runId = "run-" + System.currentTimeMillis();
        }
        scenario = context.getParameter("scenario", "default");
        env = context.getParameter("env", "local");
        rawSamples = Boolean.parseBoolean(context.getParameter("rawSamples", "true"));
        normalizeSampler = Boolean.parseBoolean(context.getParameter("normalizeSampler", "true"));
        whitelist = parseWhitelist(context.getParameter("samplerWhitelist", ""));
        flushIntervalMs = Long.parseLong(context.getParameter("flushIntervalMs", "1000"));
        if (flushIntervalMs < 200) {
            flushIntervalMs = 200;
        }

        httpClient = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(3))
                .build();
        running = true;
        scheduler = Executors.newSingleThreadScheduledExecutor(r -> {
            Thread t = new Thread(r, "perfpilot-vm-flush");
            t.setDaemon(true);
            return t;
        });
        scheduler.scheduleAtFixedRate(this::flushSafely, flushIntervalMs, flushIntervalMs, TimeUnit.MILLISECONDS);

        System.out.println("[perfpilot] listener started, url=" + baseUrl
                + ", runId=" + runId + ", scenario=" + scenario);
    }

    @Override
    public void handleSampleResults(List<SampleResult> results, BackendListenerContext context) {
        if (!running || results == null) {
            return;
        }
        for (SampleResult result : results) {
            if (result == null) {
                continue;
            }
            String label = result.getSampleLabel();
            if (label == null || label.isBlank()) {
                label = "unknown";
            }
            String sampler = normalizeSampler ? normalize(label) : label;
            if (!accept(sampler)) {
                continue;
            }
            String threadGroup = normalizeThreadGroup(result.getThreadName());
            String tags = "run_id=" + escapeTag(runId)
                    + ",scenario=" + escapeTag(scenario)
                    + ",sampler=" + escapeTag(sampler)
                    + ",thread_group=" + escapeTag(threadGroup)
                    + ",env=" + escapeTag(env);

            buckets.get().computeIfAbsent(tags, key -> new Bucket())
                    .add(result.getTime(), result.isSuccessful());

            if (rawSamples && rawLines.size() < RAW_QUEUE_LIMIT) {
                // VictoriaMetrics 只保留毫秒精度，同毫秒同标签会被去重。
                // 用有界 slot 标签把并发样本分散到 16 条序列，避免丢样本且不产生高基数。
                long ts = System.currentTimeMillis() * 1_000_000L;
                int slot = (int) (sampleSequence.getAndIncrement() % 16);
                rawLines.add("jmeter_sample," + tags + ",slot=" + slot
                        + " duration_ms=" + result.getTime() + "i"
                        + ",success=" + (result.isSuccessful() ? "1i" : "0i")
                        + " " + ts);
            }
        }
    }

    private void flushSafely() {
        try {
            flush();
        } catch (Exception e) {
            System.err.println("[perfpilot] flush failed: " + e.getMessage());
        }
    }

    private void flush() {
        if (httpClient == null) {
            return;
        }
        ConcurrentHashMap<String, Bucket> snapshot = buckets.getAndSet(new ConcurrentHashMap<>());
        List<String> lines = new ArrayList<>();
        long ts = System.currentTimeMillis() * 1_000_000L;
        int activeThreads = JMeterContextService.getNumberOfThreads();

        for (Map.Entry<String, Bucket> entry : snapshot.entrySet()) {
            long[] stats = entry.getValue().snapshot();
            lines.add("jmeter_requests," + entry.getKey()
                    + " count=" + stats[0] + "i"
                    + ",errors=" + stats[1] + "i"
                    + ",duration_sum_ms=" + stats[2] + "i"
                    + ",duration_max_ms=" + stats[3] + "i"
                    + ",active_threads=" + activeThreads + "i"
                    + " " + ts);
        }

        lines.add("jmeter_active_threads,run_id=" + escapeTag(runId)
                + ",scenario=" + escapeTag(scenario)
                + ",env=" + escapeTag(env)
                + " value=" + activeThreads + "i " + ts);

        String raw;
        while ((raw = rawLines.poll()) != null) {
            lines.add(raw);
        }

        if (lines.isEmpty()) {
            return;
        }

        String body = String.join("\n", lines);
        HttpRequest request = HttpRequest.newBuilder(URI.create(baseUrl + "/write"))
                .header("Content-Type", "text/plain; charset=utf-8")
                .timeout(Duration.ofSeconds(5))
                .POST(HttpRequest.BodyPublishers.ofString(body))
                .build();
        try {
            HttpResponse<Void> response = httpClient.send(request, HttpResponse.BodyHandlers.discarding());
            if (response.statusCode() >= 300) {
                System.err.println("[perfpilot] VictoriaMetrics write status " + response.statusCode());
            }
        } catch (Exception e) {
            System.err.println("[perfpilot] VictoriaMetrics write failed: " + e.getMessage());
        }
    }

    @Override
    public void teardownTest(BackendListenerContext context) throws Exception {
        running = false;
        if (scheduler != null) {
            scheduler.shutdownNow();
        }
        flush();
    }

    @Override
    public Arguments getDefaultParameters() {
        Arguments arguments = new Arguments();
        arguments.addArgument("url", DEFAULT_URL);
        arguments.addArgument("runId", "");
        arguments.addArgument("scenario", "default");
        arguments.addArgument("env", "local");
        arguments.addArgument("samplerWhitelist", "");
        arguments.addArgument("rawSamples", "true");
        arguments.addArgument("normalizeSampler", "true");
        arguments.addArgument("flushIntervalMs", "2000");
        return arguments;
    }

    private static String trimTrailingSlash(String url) {
        if (url == null || url.isBlank()) {
            return DEFAULT_URL;
        }
        return url.endsWith("/") ? url.substring(0, url.length() - 1) : url;
    }

    private static List<String> parseWhitelist(String raw) {
        List<String> result = new ArrayList<>();
        if (raw == null || raw.isBlank()) {
            return result;
        }
        for (String item : raw.split(",")) {
            if (!item.isBlank()) {
                result.add(item.trim());
            }
        }
        return result;
    }

    private boolean accept(String sampler) {
        if (whitelist.isEmpty()) {
            return true;
        }
        for (String item : whitelist) {
            if (item.equalsIgnoreCase(sampler)) {
                return true;
            }
        }
        return false;
    }

    /**
     * 把 UUID 和连续数字替换为占位符，防止参数进入标签造成高基数。
     */
    private static String normalize(String label) {
        String result = label.replaceAll(
                "(?i)[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", "{uuid}");
        result = result.replaceAll("\\b\\d+\\b", "{n}");
        return result.length() > 120 ? result.substring(0, 120) : result;
    }

    private static String normalizeThreadGroup(String threadName) {
        if (threadName == null || threadName.isBlank()) {
            return "unknown";
        }
        return threadName.replaceAll("\\s+\\d+-\\d+$", "")
                .replaceAll("-\\d+$", "")
                .trim();
    }

    private static String escapeTag(String value) {
        if (value == null) {
            return "unknown";
        }
        return value.replace("\\", "\\\\")
                .replace(" ", "\\ ")
                .replace(",", "\\,")
                .replace("=", "\\=");
    }

    private static final class Bucket {
        private long count;
        private long errors;
        private long durationSum;
        private long durationMax;

        synchronized void add(long duration, boolean success) {
            count++;
            if (!success) {
                errors++;
            }
            durationSum += duration;
            if (duration > durationMax) {
                durationMax = duration;
            }
        }

        synchronized long[] snapshot() {
            return new long[]{count, errors, durationSum, durationMax};
        }
    }
}
