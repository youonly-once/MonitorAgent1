// 模型选择全局状态管理
// 使用 Vue 3 ref + 模块级单例，与 useThreads 模式保持一致

import { ref } from 'vue'
import { fetchAvailableModels, type AvailableModel } from '@/api/agent'

const availableModels = ref<AvailableModel[]>([])
const selectedModel = ref<string>('')
const loading = ref(false)
const loaded = ref(false)

/** 加载模型列表（仅首次或强制刷新时拉取） */
async function loadModels(force = false): Promise<void> {
  if (loaded.value && !force) return
  loading.value = true
  try {
    availableModels.value = await fetchAvailableModels()
    loaded.value = true
  } catch (err) {
    console.error('加载模型列表失败：', err)
  } finally {
    loading.value = false
  }
}

/** 设置当前选中模型 */
function setSelectedModel(modelId: string): void {
  selectedModel.value = modelId
}

export function useModelSelect() {
  return {
    availableModels,
    selectedModel,
    loading,
    loaded,
    loadModels,
    setSelectedModel,
  }
}
