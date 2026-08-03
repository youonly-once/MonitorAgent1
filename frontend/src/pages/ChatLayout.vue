<script setup lang="ts">
import { ref } from 'vue'
import ThreadSidebar from '@/components/ThreadSidebar.vue'

/** 移动端侧边栏开关（桌面端始终展示） */
const sidebarOpen = ref(false)
</script>

<template>
  <div class="flex h-full w-full">
    <!-- 移动端遮罩 -->
    <div
      v-if="sidebarOpen"
      class="fixed inset-0 z-30 bg-black/40 md:hidden"
      @click="sidebarOpen = false"
    />

    <!-- 左侧会话列表：桌面端常驻、移动端抽屉 -->
    <div
      class="fixed inset-y-0 left-0 z-40 -translate-x-full transition-transform duration-200 md:relative md:translate-x-0 md:h-full"
      :class="{ 'translate-x-0': sidebarOpen }"
    >
      <ThreadSidebar @select="sidebarOpen = false" />
    </div>

    <!-- 右侧主区域 -->
    <div class="flex flex-1 flex-col min-h-0">
      <!-- 移动端顶栏：菜单按钮 -->
      <button
        type="button"
        class="flex items-center gap-2 border-b border-console-border px-4 py-2.5 md:hidden"
        @click="sidebarOpen = true"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" class="h-5 w-5">
          <line x1="3" y1="6" x2="21" y2="6" />
          <line x1="3" y1="12" x2="21" y2="12" />
          <line x1="3" y1="18" x2="21" y2="18" />
        </svg>
        <span class="font-mono text-sm text-console-muted">会话列表</span>
      </button>
      <router-view class="flex flex-1 min-w-0 flex-col min-h-0" />
    </div>
  </div>
</template>
