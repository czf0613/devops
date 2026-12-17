<script setup lang="ts">
import { computed } from 'vue'
import AppIcon from './AppIcon.vue'

type CheckValue = string | number
type CheckModel = boolean | CheckValue[]

const props = defineProps<{
  value?: CheckValue
  disabled?: boolean
  required?: boolean
  indeterminate?: boolean
  ariaLabel?: string
}>()
const model = defineModel<CheckModel>({ default: false })
const checked = computed(() =>
  Array.isArray(model.value)
    ? props.value !== undefined && model.value.includes(props.value)
    : Boolean(model.value),
)

function change(event: Event) {
  const target = event.target as HTMLInputElement
  if (Array.isArray(model.value) && props.value !== undefined) {
    const next = [...model.value]
    const index = next.indexOf(props.value)
    if (target.checked && index < 0) next.push(props.value)
    if (!target.checked && index >= 0) next.splice(index, 1)
    model.value = next
  } else {
    model.value = target.checked
  }
}
</script>

<template>
  <label class="app-check" :class="{ 'app-check-disabled': disabled }">
    <input
      class="sr-only app-check-input"
      type="checkbox"
      :value="value"
      :checked="checked"
      :disabled="disabled"
      :required="required"
      :aria-label="ariaLabel"
      :indeterminate.prop="indeterminate"
      @change="change"
    />
    <span class="app-check-box" aria-hidden="true">
      <AppIcon v-if="indeterminate" name="minus" :size="13" />
      <AppIcon v-else-if="checked" name="check" :size="13" />
    </span>
    <span v-if="$slots.default" class="app-check-label"><slot /></span>
  </label>
</template>

<style scoped>
.app-check {
  display: inline-flex;
  align-items: flex-start;
  gap: 10px;
  min-width: 0;
  color: var(--text);
  cursor: pointer;
  user-select: none;
  -webkit-user-select: none;
}
.app-check-disabled {
  cursor: not-allowed;
  opacity: 0.55;
}
.app-check-box {
  display: inline-grid;
  place-items: center;
  width: 18px;
  height: 18px;
  transform: translateY(3px);
  flex-shrink: 0;
  border: 1px solid var(--control-border);
  border-radius: var(--radius-sm);
  background: var(--input);
  color: var(--accent-contrast);
  transition:
    background var(--motion-fast),
    border-color var(--motion-fast);
}
.app-check-input:checked + .app-check-box,
.app-check-input:indeterminate + .app-check-box {
  background: var(--accent);
  border-color: var(--accent);
}
.app-check-input:focus-visible + .app-check-box {
  outline: 2px solid var(--accent);
  outline-offset: 3px;
}
.app-check:hover .app-check-input:not(:disabled) + .app-check-box {
  border-color: var(--line-strong);
}
.app-check-label {
  min-width: 0;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
</style>
