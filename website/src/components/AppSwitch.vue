<script setup lang="ts">
defineProps<{ checked: boolean; label: string; disabled?: boolean; describedby?: string }>()
defineEmits<{ change: [checked: boolean] }>()
</script>

<template>
  <button type="button" class="app-switch" role="switch" :aria-checked="checked"
    :aria-label="label" :aria-describedby="describedby" :disabled="disabled"
    @click="$emit('change', !checked)"><span /></button>
</template>

<style scoped>
.app-switch { display: inline-grid; place-items: center; width: 48px; height: var(--control-h-sm); padding: 4px; flex-shrink: 0; border: 1px solid var(--line); border-radius: 20px; background: var(--input); cursor: pointer; }
.app-switch span { display: block; height: 22px; width: 22px; background: var(--switch-knob); border-radius: 50%; transition: transform var(--motion-fast) var(--ease-out); }
.app-switch[aria-checked="true"] { background: var(--accent); border-color: var(--accent); }
.app-switch[aria-checked="true"] span { transform: translateX(16px); background: var(--accent-contrast); }
.app-switch:focus-visible { outline: 2px solid var(--accent); outline-offset: 4px; }
.app-switch:disabled { cursor: wait; opacity: .55; }
</style>
