<script setup lang="ts">
import ThreadSidebar from '@/components/ThreadSidebar.vue'
</script>

<template>
  <div class="flex h-full">
    <!-- 左侧会话列表 -->
    <ThreadSidebar />

    <!-- 右侧主区域：由 router-view 渲染 ChatPage -->
    <div class="flex flex-1 flex-col overflow-hidden">
      <router-view />
    </div>
  </div>
</template>
