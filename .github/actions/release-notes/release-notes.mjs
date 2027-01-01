#!/usr/bin/env node
// Gives release-please note text a user can read. It builds the changelog from
// commit subjects, so a bump of an upstream package arrives as "take colregs
// from main", which says nothing about what changed.
//
// For every commit since the last tag, this writes a BEGIN_COMMIT_OVERRIDE
// block into its merged pull request, which release-please reads in place of
// the commit message:
//
//   an upstream bump     one line per upstream change that ships
//   any other feat/fix   the "Changelog line" of its own pull request
//   any marked "none"    a hidden `chore`: no user can notice it
//
// A bump that ships none of its upstream's changes keeps its subject, so it is
// still listed and still cuts a release.
//
// A pull request that already has a block is left alone, so a hand-written
// note wins and a re-run changes nothing.
//
// UPSTREAMS names the packages, as JSON; `ships` matches the files of a change
// that reach this repository's users:
//
//   {"colregs": {"repo": "mark-brannan/colregs", "ships": "^data/"}}
//
//   node release-notes.mjs            # write the blocks
//   node release-notes.mjs --dry-run  # print them
import { execFileSync } from 'node:child_process'
import { realpathSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

// The types a caller's release-please-config.json shows to a reader.
const HEADER = /^((?:feat|fix|perf)(?:\([^)]+\))?!?): (.+?)(?: \(#(\d+)\))?$/

export function parseSubject(subject) {
  const match = HEADER.exec(subject)
  return match && { prefix: match[1], text: match[2], number: match[3] }
}

export const numberOf = (subject) => /\(#(\d+)\)$/.exec(subject)?.[1]

/** The "Changelog line" a pull request body carries, or null if left blank. */
export function changelogLine(body) {
  const lines = (body ?? '').replace(/<!--[\s\S]*?-->/g, '').split(/\r?\n/)
  const start = lines.findIndex((l) => /^## Changelog line\b/.test(l))
  if (start < 0) return null
  const rest = lines.slice(start + 1)
  const end = rest.findIndex((l) => l.startsWith('## ') || l === 'BEGIN_COMMIT_OVERRIDE')
  const line = (end < 0 ? rest : rest.slice(0, end))
    .filter((l) => !/^\s*- \[[ x]\]/i.test(l))
    .join(' ')
    .replace(/\s+/g, ' ')
    .trim()
  return line || null
}

/** A change its author says no user can notice. */
export const isNone = (line) => /^none\.?$/i.test(line ?? '')

/** The git ref a lockfile holds a package at: the commit of a git dependency,
 * the release tag of an npm one. */
export function lockedRef(lock, name) {
  const entry = lock.packages?.[`node_modules/${name}`]
  if (!entry) return undefined
  return /^git\+.*#([0-9a-f]{40})$/.exec(entry.resolved ?? '')?.[1] ?? `v${entry.version}`
}

/** What one merged pull request puts in the release notes, or null to leave its
 * subject as it is. `upstream` is null when it bumps no upstream. */
export function notesFor({ change, own, upstream }) {
  const notes = [...(upstream ?? [])]
  if (change && own && !isNone(own)) notes.unshift(`${change.prefix}: ${own}`)
  if (notes.length) return notes
  if (change && !upstream && isNone(own))
    return [`chore${change.prefix.replace(/^[a-z]+|!$/g, '')}: ${change.text}`]
  return null
}

// release-please's own markers. In a note they would end the block early.
const MARKER = /(BEGIN|END)_(COMMIT|VERSION)_OVERRIDE/g

export const overrideBlock = (notes) => {
  const text = notes.join('\n\n').replace(MARKER, '$1 $2 OVERRIDE')
  return `BEGIN_COMMIT_OVERRIDE\n${text}\nEND_COMMIT_OVERRIDE`
}

const run = (command, args, input) =>
  execFileSync(command, args, { encoding: 'utf8', input, maxBuffer: 64 * 1024 * 1024 }).trim()
const api = (path) => JSON.parse(run('gh', ['api', path]))

function upstreamNotes({ repo, ships }, from, to) {
  const { commits } = api(`repos/${repo}/compare/${from}...${to}`)
  return commits.flatMap(({ commit }) => {
    const change = parseSubject(commit.message.split('\n')[0])
    if (!change?.number) return []
    const pull = `repos/${repo}/pulls/${change.number}`
    const files = api(`${pull}/files?per_page=100`)
    if (!files.some((f) => new RegExp(ships).test(f.filename))) return []
    const { body, html_url } = api(pull)
    const line = changelogLine(body)
    if (isNone(line)) return []
    return [`${change.prefix}: ${line ?? change.text} ([details](${html_url}))`]
  })
}

function main() {
  const repo = process.env.GITHUB_REPOSITORY
  const upstreams = Object.entries(JSON.parse(process.env.UPSTREAMS || '{}'))
  const dryRun = process.argv.includes('--dry-run')
  const lockAt = (ref) =>
    upstreams.length ? JSON.parse(run('git', ['show', `${ref}:package-lock.json`])) : {}

  const tag = run('git', ['describe', '--tags', '--abbrev=0', '--match', 'v*'])
  const commits = run('git', ['log', '--format=%H %s', `${tag}..HEAD`])
  for (const line of commits.split('\n').filter(Boolean)) {
    const sha = line.slice(0, 40)
    const subject = line.slice(41)
    const number = numberOf(subject)
    if (!number) continue

    const change = parseSubject(subject)
    const before = lockAt(`${sha}~1`)
    const after = lockAt(sha)
    const bumps = upstreams
      .map(([name, upstream]) => [upstream, lockedRef(before, name), lockedRef(after, name)])
      .filter(([, from, to]) => from && to && from !== to)
    if (!bumps.length && !change) continue

    const { body } = api(`repos/${repo}/pulls/${number}`)
    if (body?.includes('BEGIN_COMMIT_OVERRIDE')) continue

    const notes = notesFor({
      change,
      own: changelogLine(body),
      upstream: bumps.length ? bumps.flatMap((bump) => upstreamNotes(...bump)) : null
    })
    if (!notes) continue

    const block = overrideBlock(notes)
    console.log(`#${number}\n${block}\n`)
    if (dryRun) continue
    run(
      'gh',
      ['api', '-X', 'PATCH', `repos/${repo}/pulls/${number}`, '--input', '-'],
      JSON.stringify({ body: `${body ?? ''}\n\n${block}\n` })
    )
  }
}

if (process.argv[1] && realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)) main()
