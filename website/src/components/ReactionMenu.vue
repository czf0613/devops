<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { api, errorText } from '../api'
import { emojiLabels, type Reaction } from '../collaboration'
import AppIcon from './AppIcon.vue'
const props = defineProps<{
  repositoryId: number
  number: number
  reactions: Reaction[]
  commentId?: number
  disabled?: boolean
}>()
const emit = defineEmits<{ updated: []; error: [message: string] }>()
const busy = ref(false)
const root = ref<HTMLElement>()
function closePicker(restoreFocus = false) {
  const menu = root.value?.querySelector<HTMLDetailsElement>('details')
  if (!menu) return
  const wasOpen = menu.open
  menu.open = false
  if (restoreFocus && wasOpen) menu.querySelector<HTMLElement>('summary')?.focus()
}
function outside(event: PointerEvent) {
  if (!root.value?.contains(event.target as Node)) closePicker()
}
function focusout(event: FocusEvent) {
  const target = event.relatedTarget as Node | null
  if (target && !root.value?.contains(target)) closePicker()
}
onMounted(() => document.addEventListener('pointerdown', outside))
onUnmounted(() => document.removeEventListener('pointerdown', outside))
async function toggle(emoji: string) {
  busy.value = true
  try {
    await api(`/repositories/${props.repositoryId}/items/${props.number}/reaction`, 'PUT', {
      emoji,
      comment_id: props.commentId || null,
      active: !props.reactions.some((r) => r.emoji === emoji && r.mine),
    })
    emit('updated')
  } catch (cause) {
    emit('error', errorText(cause))
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <div ref="root" class="reactions">
    <button
      v-for="reaction in reactions"
      :key="reaction.emoji"
      :disabled="disabled || busy"
      :class="{ mine: reaction.mine }"
      :aria-pressed="reaction.mine"
      :aria-label="`${emojiLabels[reaction.emoji]} ${reaction.count}`"
      @click="toggle(reaction.emoji)"
    >
      {{ emojiLabels[reaction.emoji] }} {{ reaction.count }}
    </button>
    <details v-if="!disabled" @keydown.esc.stop.prevent="closePicker(true)" @focusout="focusout">
      <summary aria-label="添加表态"><AppIcon name="smile" :size="16" /></summary>
      <div class="reaction-picker">
        <button
          v-for="(emoji, key) in emojiLabels"
          :key="key"
          :disabled="busy"
          :aria-label="emoji"
          @click="toggle(key); closePicker(true)"
        >
          {{ emoji }}
        </button>
      </div>
    </details>
  </div>
</template>
