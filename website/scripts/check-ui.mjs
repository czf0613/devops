// UI 静态门禁：按 ui-anti-patterns / ui-design-system / ui-microcopy 收敛可机器检查的规则。
// 白名单仅两处：style.css 是唯一主题定义文件；GuideView 的 GitHub Desktop 示意图有意使用明色。
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative, resolve, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = resolve(fileURLToPath(new URL('../src', import.meta.url)))
const files = []
function walk(dir) {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) walk(path)
    else if (/\.(vue|css|ts)$/.test(path)) files.push(path)
  }
}
walk(root)

const failures = []
function check(path, text, rule, pattern, offset = 0) {
  const lines = text.split(/\r?\n/)
  lines.forEach((line, index) => {
    pattern.lastIndex = 0
    if (pattern.test(line)) {
      failures.push(`${relative(root, path)}:${index + 1 + offset} [${rule}] ${line.trim().slice(0, 120)}`)
    }
  })
}
const styleOf = (text) => {
  const match = /<style[^>]*>([\s\S]*?)<\/style>/.exec(text)
  return match ? match[1] : ''
}
const templateOf = (text) => text.slice(0, text.search(/<style\b/) === -1 ? text.length : text.search(/<style\b/))
const colorLiteral = /#[0-9a-fA-F]{3,8}\b|rgba?\(/
const rawInputAllowed = new Set([
  'components/AppInput.vue',
  'components/AppSelect.vue',
  'components/AppCheckbox.vue',
  'components/DiscussionEditor.vue',
])

for (const path of files) {
  const rel = relative(root, path).split(sep).join('/')
  const text = readFileSync(path, 'utf8')
  const isVue = path.endsWith('.vue')
  const isCss = path.endsWith('.css')
  const isStyleFile = isCss || isVue
  const illustration = rel === 'views/GuideView.vue'
  const themeFile = rel === 'style.css'

  if (isVue) {
    const template = templateOf(text)
    if (!illustration) {
      check(path, template, 'D1 原生日期/颜色/下拉控件', /<select\b|type="date"|type="color"/)
      check(path, template, 'D10 文本字符冒充图标', />\s*(?:＋|◉|☏|•••|☺|↑|↓|▸|▾|✓|×)\s*</)
    }
    if (!rawInputAllowed.has(rel)) {
      check(path, template, 'CTL 原生输入框绕过 AppInput', /<input\b/)
    }
  }

  if (isStyleFile) {
    const css = isVue ? styleOf(text) : text
    const offset = isVue
      ? text.slice(0, text.indexOf('>', text.indexOf('<style')) + 1).split('\n').length - 1
      : 0
    check(path, css, 'D4 z-index 裸值', /z-index:\s*\d/)
    check(path, css, 'D5 appearance 改造原生控件', /(?:^|[;{\s])appearance:/)
    if (!illustration) {
      check(path, css, 'D9 字号小于 12px', /font-size:\s*(?:[0-9]|1[01])px/, offset)
    }
    if (!themeFile && !illustration) {
      check(path, css, 'D2 硬编码颜色', colorLiteral, offset)
    }
    if (rel.startsWith('components/')) {
      css.split(/\r?\n/).forEach((line, index) => {
        const match = /^\s*margin(?:-[a-z]+)?:\s*([^;]+)/.exec(line)
        if (match && !/^(0|auto)(\s+(0|auto))*$/.test(match[1].trim())) {
          failures.push(
            `${relative(root, path)}:${index + 1 + offset} [D3 组件自带 margin] ${line.trim().slice(0, 120)}`,
          )
        }
      })
    }
  }

  check(
    path,
    text,
    'CPY-02 开发期文案泄漏',
    /mock|MOCK|测试数据|一期|二期|内测|TODO|暂未实现|敬请期待|lorem|待真机/,
  )
}

if (failures.length) {
  console.error(`UI 静态门禁失败（${failures.length}）：`)
  for (const failure of failures) console.error(`  ${failure}`)
  process.exit(1)
}
console.log(`UI 静态门禁通过（检查 ${files.length} 个文件）。`)
