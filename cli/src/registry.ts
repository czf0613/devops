import type { Command } from 'commander'
import { clientFor, context, type Options } from './context.js'
import { jsonOptions, output, registryFields } from './output.js'
import type {
  DevOpsClient,
  RegistryImage,
  RegistryNamespace,
  RegistryNamespaces,
  RegistryTag,
  Repository,
} from './sdk.js'

interface RegistryTarget {
  repo: Repository
  namespace: RegistryNamespace
  host: string
}

interface ParsedReference {
  namespace: string
  image: string
  tag?: string
  digest?: string
  host?: string
}

interface RegistryRow {
  repository: string
  repositoryId: number
  namespace: string
  namespaceId: number
  image: string
  name: string
  tag: string | null
  digest: string | null
  reference: string
  sizeBytes: number | null
  mediaType: string | null
  platforms: string[]
}

async function allRepositories(client: DevOpsClient): Promise<Repository[]> {
  const rows: Repository[] = []
  for await (const page of client.pages<Repository>('/api/repositories')) rows.push(...page.items)
  return rows
}

async function targets(client: DevOpsClient, repos: Repository[]): Promise<RegistryTarget[]> {
  const result: RegistryTarget[] = []
  for (const repo of repos) {
    const listing: RegistryNamespaces = await client.registry(repo.id)
    if (!listing.enabled) throw new Error('Registry is not enabled on this server')
    for (const namespace of listing.items)
      result.push({ repo, namespace, host: listing.host })
  }
  return result
}

function row(
  target: RegistryTarget,
  image: RegistryImage,
  tag: RegistryTag | undefined,
): RegistryRow {
  const name = `${target.namespace.name}/${image.name}`
  const tagName = tag?.tag ?? null
  return {
    repository: target.repo.full_name,
    repositoryId: target.repo.id,
    namespace: target.namespace.name,
    namespaceId: target.namespace.id,
    image: image.name,
    name,
    tag: tagName,
    digest: tag?.digest ?? null,
    reference: tagName ? `${target.host}/${name}:${tagName}` : `${target.host}/${name}`,
    sizeBytes: tag?.size_bytes ?? null,
    mediaType: tag?.media_type ?? null,
    platforms: tag?.platforms ?? [],
  }
}

async function imageRows(
  client: DevOpsClient,
  targetsToRead: RegistryTarget[],
): Promise<RegistryRow[]> {
  const rows: RegistryRow[] = []
  for (const target of targetsToRead) {
    if (!target.namespace.enabled) continue
    for await (const imagePage of client.registryImages(target.repo.id, target.namespace.id)) {
      for (const image of imagePage.items) {
        let count = 0
        for await (const tagPage of client.registryTags(
          target.repo.id,
          target.namespace.id,
          image.name,
        )) {
          for (const tag of tagPage.items) {
            count++
            rows.push(row(target, image, tag))
          }
        }
        // Distribution keeps directories whose last tag was removed until the
        // registry-gc worker prunes them; keep those visible as untagged images.
        if (count === 0) rows.push(row(target, image, undefined))
      }
    }
  }
  return rows
}

function parseReference(value: string, namespaces: Set<string>): ParsedReference {
  let reference = value.trim()
  if (!reference || /\s/.test(reference) || reference.includes('://') || /[?#]/.test(reference))
    throw new Error('Invalid registry reference')
  let digest: string | undefined
  const at = reference.lastIndexOf('@')
  if (at >= 0) {
    digest = reference.slice(at + 1)
    reference = reference.slice(0, at)
    if (!/^sha256:[a-f0-9]{64}$/.test(digest))
      throw new Error('Digest must be sha256:<64 hex characters>')
  }
  let tag: string | undefined
  const slash = reference.lastIndexOf('/')
  const colon = reference.lastIndexOf(':')
  if (colon > slash) {
    tag = reference.slice(colon + 1)
    reference = reference.slice(0, colon)
    if (!/^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$/.test(tag)) throw new Error('Invalid image tag')
  }
  if (!tag && !digest)
    throw new Error(
      'Specify an image tag or digest, e.g. namespace/image:tag or namespace/image@sha256:...',
    )
  const parts = reference.split('/')
  if (parts.some((part) => !part || part === '.' || part === '..'))
    throw new Error('Invalid registry reference')
  let host: string | undefined
  let namespace: string
  if (namespaces.has(parts[0])) {
    namespace = parts.shift()!
  } else if (parts.length >= 3 && namespaces.has(parts[1])) {
    host = parts.shift()
    namespace = parts.shift()!
  } else {
    throw new Error(`Registry namespace not found: ${parts[0]}`)
  }
  const image = parts.join('/')
  if (!image) throw new Error('Invalid registry reference')
  return { namespace, image, tag, digest, host }
}

async function resolveDigest(
  client: DevOpsClient,
  target: RegistryTarget,
  reference: ParsedReference,
): Promise<string> {
  if (reference.digest) return reference.digest
  let found: RegistryTag | undefined
  for await (const page of client.registryTags(
    target.repo.id,
    target.namespace.id,
    reference.image,
  )) {
    found = page.items.find((item) => item.tag === reference.tag)
    if (found) break
  }
  if (!found) throw new Error(`Registry tag not found: ${reference.tag}`)
  if (!found.digest) throw new Error(`Registry tag has no digest: ${reference.tag}`)
  return found.digest
}

export function registerRegistry(program: Command) {
  const registry = program
    .command('registry')
    .description('List and delete images in the DevOps Registry')

  const list = registry
    .command('list')
    .description('List images in registries visible to the current user')
  jsonOptions(list, registryFields)
  list.action(async (_options: unknown, cmd: Command) => {
    const options: Options = cmd.optsWithGlobals()
    let client: DevOpsClient
    let repos: Repository[]
    if (options.repo) {
      const resolved = await context(options)
      client = resolved.client
      repos = [resolved.repo]
    } else {
      client = await clientFor(options)
      repos = await allRepositories(client)
    }
    const rows = await imageRows(client, await targets(client, repos))
    output(rows, options, () =>
      rows
        .map(
          (item) =>
            `${item.reference}\t${item.digest ?? '-'}\t${item.sizeBytes ?? '-'}\t${item.repository}`,
        )
        .join('\n'),
    )
  })

  const remove = registry
    .command('delete <reference>')
    .description('Delete one image manifest digest from the Registry')
    .option('--yes', 'Confirm manifest deletion')
  remove.action(async (value: string, _options: unknown, cmd: Command) => {
    const options: Options = cmd.optsWithGlobals()
    if (!options.yes) throw new Error('Use --yes to confirm registry manifest deletion')
    let client: DevOpsClient
    let repos: Repository[]
    if (options.repo) {
      const resolved = await context(options)
      client = resolved.client
      repos = [resolved.repo]
    } else {
      client = await clientFor(options)
      repos = await allRepositories(client)
    }
    const available = await targets(client, repos)
    const reference = parseReference(
      value,
      new Set(available.map((target) => target.namespace.name)),
    )
    const target = available.find((item) => item.namespace.name === reference.namespace)
    if (!target) throw new Error(`Registry namespace not found: ${reference.namespace}`)
    if (!target.namespace.enabled)
      throw new Error(`Registry namespace is not bound or enabled: ${reference.namespace}`)
    const host = new URL(client.origin).host
    if (reference.host && reference.host !== target.host && reference.host !== host)
      throw new Error(`Reference host does not match this Registry: ${reference.host}`)
    const digest = await resolveDigest(client, target, reference)
    await client.deleteRegistryManifest(target.repo.id, target.namespace.id, reference.image, digest)
    console.error(`Deleted ${reference.namespace}/${reference.image}@${digest}`)
  })
}
