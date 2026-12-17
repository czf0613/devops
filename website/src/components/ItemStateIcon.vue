<script setup lang="ts">
import { computed } from 'vue'
import AppIcon from './AppIcon.vue'

const props = defineProps<{ state: string; kind?: string }>()
const name = computed(() => {
  if (props.state === 'merged') return 'merge'
  if (props.state === 'closed') return 'check-circle'
  if (props.kind === 'pull') return 'pull'
  return 'circle-dot'
})
const label = computed(() => {
  if (props.state === 'merged') return '已合并'
  if (props.state === 'closed') return '已关闭'
  return props.kind === 'pull' ? '开放中 Pull request' : '开放中 Issue'
})
</script>

<template>
  <AppIcon :name="name" :size="18" class="item-state-icon" :label="label" />
</template>

<style scoped>
.item-state-icon {
  flex-shrink: 0;
}
</style>
