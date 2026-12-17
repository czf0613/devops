<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, useId, watch } from 'vue'
import AppIcon from './AppIcon.vue'

interface DayCell {
  date: string
  day: number
  inMonth: boolean
  today: boolean
  selected: boolean
}
interface DateParts {
  y: number
  m: number
  d: number
}

const props = withDefaults(
  defineProps<{
    label?: string
    hideLabel?: boolean
    disabled?: boolean
    placeholder?: string
    clearable?: boolean
  }>(),
  { placeholder: '选择日期', clearable: true },
)
const value = defineModel<string>({ default: '' })
const id = useId()
const trigger = ref<HTMLButtonElement>()
const popup = ref<HTMLElement>()
const open = ref(false)
const placement = ref({ left: '0px', top: '0px' })
const now = new Date()
const todayParts: DateParts = {
  y: now.getFullYear(),
  m: now.getMonth(),
  d: now.getDate(),
}
const viewYear = ref(todayParts.y)
const viewMonth = ref(todayParts.m)
const focused = ref<DateParts | null>(null)
const weekdayLabels = ['一', '二', '三', '四', '五', '六', '日']

function pad(value: number) {
  return String(value).padStart(2, '0')
}
function keyOf(parts: DateParts) {
  return `${parts.y}-${pad(parts.m + 1)}-${pad(parts.d)}`
}
function parseDate(text: string): DateParts | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text)
  if (!match) return null
  const parts = { y: Number(match[1]), m: Number(match[2]) - 1, d: Number(match[3]) }
  const check = new Date(parts.y, parts.m, parts.d)
  if (check.getFullYear() !== parts.y || check.getMonth() !== parts.m || check.getDate() !== parts.d) return null
  return parts
}
function daysInMonth(y: number, m: number) {
  return new Date(y, m + 1, 0).getDate()
}
function normalize(parts: DateParts): DateParts {
  const date = new Date(parts.y, parts.m, parts.d)
  return { y: date.getFullYear(), m: date.getMonth(), d: date.getDate() }
}
function addDays(parts: DateParts, delta: number) {
  return normalize({ ...parts, d: parts.d + delta })
}
function addMonths(parts: DateParts, delta: number) {
  const target = new Date(parts.y, parts.m + delta, 1)
  const day = Math.min(parts.d, daysInMonth(target.getFullYear(), target.getMonth()))
  return { y: target.getFullYear(), m: target.getMonth(), d: day }
}

const selected = computed(() => parseDate(value.value))
const cells = computed<DayCell[]>(() => {
  const first = new Date(viewYear.value, viewMonth.value, 1)
  const offset = (first.getDay() + 6) % 7
  const start = new Date(viewYear.value, viewMonth.value, 1 - offset)
  return Array.from({ length: 42 }, (_, index) => {
    const date = new Date(start.getFullYear(), start.getMonth(), start.getDate() + index)
    const parts = keyOf({ y: date.getFullYear(), m: date.getMonth(), d: date.getDate() })
    return {
      date: parts,
      day: date.getDate(),
      inMonth: date.getMonth() === viewMonth.value,
      today: parts === keyOf(todayParts),
      selected: parts === value.value,
    }
  })
})
const monthLabel = computed(() => `${viewYear.value} 年 ${viewMonth.value + 1} 月`)

function position() {
  if (!open.value || !trigger.value) return
  const rect = trigger.value.getBoundingClientRect()
  const width = popup.value?.offsetWidth || 288
  const height = popup.value?.offsetHeight || 328
  const below = window.innerHeight - rect.bottom - 12
  const up = below < height && rect.top - 12 > below
  placement.value = {
    left: `${Math.max(12, Math.min(rect.left, window.innerWidth - width - 12))}px`,
    top: `${Math.max(12, up ? rect.top - height - 6 : Math.min(window.innerHeight - height - 12, rect.bottom + 6))}px`,
  }
}
function focusDay(parts: DateParts) {
  void nextTick(() => {
    popup.value?.querySelector<HTMLElement>(`[data-date="${keyOf(parts)}"]`)?.focus()
  })
}
function show() {
  if (props.disabled) return
  const base = selected.value || todayParts
  viewYear.value = base.y
  viewMonth.value = base.m
  focused.value = { ...base }
  open.value = true
  void nextTick(() => {
    position()
    focusDay(focused.value || base)
  })
}
function close(restoreFocus = false) {
  if (!open.value) return
  open.value = false
  if (restoreFocus) trigger.value?.focus()
}
function toggle() {
  if (open.value) close(true)
  else show()
}
function choose(date: string) {
  value.value = date
  close(true)
}
function clear() {
  value.value = ''
  close(true)
}
function stepMonth(delta: number) {
  const next = addMonths(focused.value || { y: viewYear.value, m: viewMonth.value, d: 1 }, delta)
  viewYear.value = next.y
  viewMonth.value = next.m
  focused.value = next
  position()
  focusDay(next)
}
function onTriggerKeydown(event: KeyboardEvent) {
  if (props.disabled || event.isComposing || event.keyCode === 229) return
  if (event.key === 'ArrowDown' && !open.value) {
    event.preventDefault()
    show()
  } else if (event.key === 'Escape' && open.value) {
    event.preventDefault()
    close(true)
  }
}
function onGridKeydown(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229) return
  if (event.key === 'Escape') {
    event.preventDefault()
    event.stopPropagation()
    close(true)
    return
  }
  const current = focused.value || selected.value || todayParts
  let next: DateParts | null = null
  if (event.key === 'ArrowLeft') next = addDays(current, -1)
  else if (event.key === 'ArrowRight') next = addDays(current, 1)
  else if (event.key === 'ArrowUp') next = addDays(current, -7)
  else if (event.key === 'ArrowDown') next = addDays(current, 7)
  else if (event.key === 'Home') next = addDays(current, -((new Date(current.y, current.m, current.d).getDay() + 6) % 7))
  else if (event.key === 'End') next = addDays(current, 6 - ((new Date(current.y, current.m, current.d).getDay() + 6) % 7))
  else if (event.key === 'PageUp') next = addMonths(current, -1)
  else if (event.key === 'PageDown') next = addMonths(current, 1)
  if (!next) return
  event.preventDefault()
  focused.value = next
  if (next.y !== viewYear.value || next.m !== viewMonth.value) {
    viewYear.value = next.y
    viewMonth.value = next.m
    position()
  }
  focusDay(next)
}
function onDayFocus(parts: DateParts) {
  focused.value = parts
}
function outside(event: PointerEvent) {
  if (
    open.value &&
    !trigger.value?.contains(event.target as Node) &&
    !popup.value?.contains(event.target as Node)
  ) {
    close()
  }
}
function focusout(event: FocusEvent) {
  const target = event.relatedTarget as Node | null
  if (!trigger.value?.contains(target) && !popup.value?.contains(target)) close()
}
watch(
  () => props.disabled,
  (disabled) => {
    if (disabled) close()
  },
)
onMounted(() => {
  document.addEventListener('pointerdown', outside)
  window.addEventListener('resize', position)
  window.addEventListener('scroll', position, true)
})
onUnmounted(() => {
  document.removeEventListener('pointerdown', outside)
  window.removeEventListener('resize', position)
  window.removeEventListener('scroll', position, true)
})
</script>

<template>
  <div class="form-field app-date" :class="{ 'field-unlabelled': !label || hideLabel }">
    <label v-if="label && !hideLabel" :for="id">{{ label }}</label>
    <span v-else-if="label" :id="`${id}-label`" class="sr-only">{{ label }}</span>
    <button
      :id="id"
      ref="trigger"
      type="button"
      class="date-trigger select-trigger"
      :class="{ expanded: open }"
      :disabled="disabled"
      :aria-expanded="open"
      aria-haspopup="dialog"
      :aria-controls="open ? `${id}-popup` : undefined"
      :aria-labelledby="label && hideLabel ? `${id}-label` : undefined"
      @click="toggle"
      @keydown="onTriggerKeydown"
      @blur="focusout"
    >
      <span :class="{ 'date-placeholder': !value }">{{ value || placeholder }}</span>
      <AppIcon name="calendar" :size="16" />
    </button>
    <Teleport to="body">
      <div
        v-if="open"
        :id="`${id}-popup`"
        ref="popup"
        class="date-popup"
        role="dialog"
        :aria-label="label || '选择日期'"
        :style="placement"
        @keydown="onGridKeydown"
        @blur="focusout"
      >
        <div class="date-heading">
          <button type="button" class="date-nav" aria-label="上个月" @click="stepMonth(-1)">
            <AppIcon name="left" :size="16" />
          </button>
          <strong aria-live="polite">{{ monthLabel }}</strong>
          <button type="button" class="date-nav" aria-label="下个月" @click="stepMonth(1)">
            <AppIcon name="right" :size="16" />
          </button>
        </div>
        <div class="date-weekdays" aria-hidden="true">
          <span v-for="label in weekdayLabels" :key="label">{{ label }}</span>
        </div>
        <div class="date-grid">
          <button
            v-for="cell in cells"
            :key="cell.date"
            type="button"
            class="date-cell"
            :class="{ outside: !cell.inMonth, today: cell.today, selected: cell.selected }"
            :data-date="cell.date"
            :tabindex="(focused ? keyOf(focused) : cell.today ? keyOf(todayParts) : cell.date) === cell.date ? 0 : -1"
            :aria-label="cell.date"
            :aria-pressed="cell.selected"
            :aria-current="cell.today ? 'date' : undefined"
            @focus="onDayFocus({ y: Number(cell.date.slice(0, 4)), m: Number(cell.date.slice(5, 7)) - 1, d: Number(cell.date.slice(8, 10)) })"
            @click="choose(cell.date)"
          >
            {{ cell.day }}
          </button>
        </div>
        <div class="date-footer">
          <button type="button" class="text-button" @click="choose(keyOf(todayParts))">今天</button>
          <button v-if="clearable && value" type="button" class="text-button" @click="clear">清除</button>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.field-unlabelled {
  margin: 0;
}
.date-trigger {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  width: 100%;
  text-align: left;
}
.date-trigger .app-icon {
  color: var(--muted);
  transition: transform var(--motion-fast);
}
.date-trigger.expanded .app-icon {
  color: var(--accent);
  transform: none;
}
.date-placeholder {
  color: var(--text-faint);
}
.date-popup {
  position: fixed;
  z-index: var(--z-popover);
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  width: 288px;
  padding: var(--space-4);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-md);
  background: var(--surface-raised);
  box-shadow: 0 14px 44px var(--overlay-popover);
  color: var(--text);
  user-select: none;
  -webkit-user-select: none;
}
.date-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
}
.date-heading strong {
  font-size: var(--font-size-sm);
  font-weight: 600;
}
.date-nav {
  display: inline-grid;
  place-items: center;
  width: var(--control-h-sm);
  height: var(--control-h-sm);
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--muted);
}
.date-nav:hover {
  background: var(--surface-hover);
  color: var(--text);
}
.date-weekdays,
.date-grid {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 2px;
}
.date-weekdays span {
  padding: 4px 0;
  color: var(--text-faint);
  font-size: var(--font-size-xs);
  text-align: center;
}
.date-cell {
  display: inline-grid;
  place-items: center;
  height: 32px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text);
  font-size: var(--font-size-xs);
  font-variant-numeric: tabular-nums;
}
.date-cell:hover {
  background: var(--surface-hover);
}
.date-cell.outside {
  color: var(--text-faint);
}
.date-cell.today {
  border-color: var(--accent-border-soft);
}
.date-cell.selected {
  background: var(--accent);
  border-color: var(--accent);
  color: var(--accent-contrast);
  font-weight: 650;
}
.date-cell:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 1px;
}
.date-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  padding-top: var(--space-2);
  border-top: 1px solid var(--line);
}
</style>
