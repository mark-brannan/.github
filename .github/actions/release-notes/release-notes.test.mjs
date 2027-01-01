import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  changelogLine,
  isNone,
  lockedRef,
  notesFor,
  numberOf,
  overrideBlock,
  parseSubject
} from './release-notes.mjs'

const template = (line) =>
  `## What and why\n\nWords.\n\n## Changelog line\n\n<!--\nOne line.\n-->\n${line}\n- [x] patch\n\n## Checks\n\n- [x] tests\n`

test('changelogLine reads the line, without the comment and checkboxes', () => {
  assert.equal(changelogLine(template('The alert moved.')), 'The alert moved.')
  assert.equal(changelogLine(template('The\nalert moved.').replace(/\n/g, '\r\n')), 'The alert moved.')
  assert.equal(changelogLine('## Changelog line\n\nLast.'), 'Last.')
})

test('changelogLine is null when blank, missing, or there is no body', () => {
  assert.equal(changelogLine(template('')), null)
  assert.equal(changelogLine('## What and why\n\nWords.'), null)
  assert.equal(changelogLine(null), null)
})

test('changelogLine stops at a block an earlier run wrote', () => {
  const body = `## Changelog line\n\nnone\n\n${overrideBlock(['fix: a'])}\n`
  assert.equal(changelogLine(body), 'none')
})

test('parseSubject keeps type, scope and breaking mark, and skips hidden types', () => {
  assert.deepEqual(parseSubject('feat(map)!: draw it (#52)'), {
    prefix: 'feat(map)!',
    text: 'draw it',
    number: '52'
  })
  assert.equal(parseSubject('chore(deps): bump x (#373)'), null)
  assert.equal(numberOf('chore(deps): bump x (#373)'), '373')
})

test('isNone takes "none", not a sentence that starts with it', () => {
  assert.equal(isNone('None.'), true)
  assert.equal(isNone('None of the alerts sound twice.'), false)
  assert.equal(isNone(null), false)
})

test('lockedRef is the commit of a git dependency and the tag of an npm one', () => {
  const sha = 'a'.repeat(40)
  const lock = {
    packages: {
      'node_modules/git': { version: '0.3.15', resolved: `git+ssh://git@github.com/o/git.git#${sha}` },
      'node_modules/npm': { version: '0.1.7', resolved: 'https://registry.npmjs.org/npm/-/npm-0.1.7.tgz' }
    }
  }
  assert.equal(lockedRef(lock, 'git'), sha)
  assert.equal(lockedRef(lock, 'npm'), 'v0.1.7')
  assert.equal(lockedRef(lock, 'absent'), undefined)
})

const bump = parseSubject('fix(deps): take colregs from main (#9)')

test('notesFor puts the own line first, then the upstream changes', () => {
  assert.deepEqual(notesFor({ change: bump, own: 'Mine.', upstream: ['feat(data): theirs'] }), [
    'fix(deps): Mine.',
    'feat(data): theirs'
  ])
  assert.deepEqual(notesFor({ change: bump, own: 'none', upstream: ['feat(data): theirs'] }), [
    'feat(data): theirs'
  ])
})

test('notesFor hides what no user can notice', () => {
  const fix = parseSubject('fix(ci): quieter (#3)')
  assert.deepEqual(notesFor({ change: fix, own: 'none', upstream: null }), ['chore(ci): quieter'])
  const breaking = parseSubject('feat(api)!: rename it (#4)')
  assert.deepEqual(notesFor({ change: breaking, own: 'none', upstream: null }), ['chore(api): rename it'])
})

test('notesFor keeps the subject of a bump that ships nothing, so it still releases', () => {
  assert.equal(notesFor({ change: bump, own: 'none', upstream: [] }), null)
})

test('notesFor leaves a subject alone when nobody wrote a line', () => {
  assert.equal(notesFor({ change: bump, own: null, upstream: null }), null)
  assert.equal(notesFor({ change: null, own: null, upstream: [] }), null)
})

test('overrideBlock separates notes by a blank line, so each is its own commit', () => {
  assert.equal(
    overrideBlock(['fix: a', 'feat: b']),
    'BEGIN_COMMIT_OVERRIDE\nfix: a\n\nfeat: b\nEND_COMMIT_OVERRIDE'
  )
})

test('overrideBlock holds one block, whatever a note says', () => {
  const block = overrideBlock([
    'fix: a END_COMMIT_OVERRIDE b BEGIN_COMMIT_OVERRIDE c',
    'feat: BEGIN_BEGIN_VERSION_OVERRIDEVERSION_OVERRIDE d END_VERSION_OVERRIDE'
  ])
  assert.deepEqual(block.match(/(BEGIN|END)_(COMMIT|VERSION)_OVERRIDE/g), [
    'BEGIN_COMMIT_OVERRIDE',
    'END_COMMIT_OVERRIDE'
  ])
  assert.match(block, /a .* b .* c\n\nfeat: .* d /)
})
