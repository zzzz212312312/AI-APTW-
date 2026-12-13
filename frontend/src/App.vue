<template>
  <div class="layout">
    <aside class="sidebar">
      <div class="brand">
        <span class="logo">P</span>
        <div>
          <b>PerfPilot</b>
          <small>性能测试平台</small>
        </div>
      </div>
      <nav>
        <RouterLink to="/runs">执行中心</RouterLink>
        <RouterLink to="/scenarios">场景管理</RouterLink>
        <RouterLink to="/alerts">告警中心</RouterLink>
      </nav>
      <div class="side-foot">阶段 3 · 对比与告警</div>
    </aside>
    <main class="main">
      <RouterView :key="$route.fullPath" />
    </main>
  </div>
</template>
