/**
 * Client-side canonicalized POSIX glob matcher for the Contract Studio dry-run preview.
 * IMPORTANT: Security decisions in production must be enforced server-side.
 */

export interface PathEvaluationResult {
  verdict: 'verified' | 'blocked' | 'review'
  label: 'ALLOW' | 'DENY' | 'ESCALATE'
  reason: string
  normalizedPath: string
}

export function normalizeRepoPath(rawPath: string): {
  valid: boolean
  normalized: string
  error?: string
} {
  const trimmed = rawPath.trim()
  if (!trimmed) {
    return { valid: false, normalized: '', error: 'Enter a repository path to evaluate.' }
  }
  if (/[\0\r\n]/.test(trimmed)) {
    return { valid: false, normalized: '', error: 'Path contains invalid control characters.' }
  }

  // Convert Windows separators to POSIX and collapse duplicate slashes
  let posix = trimmed.replace(/\\/g, '/').replace(/\/+/g, '/')
  // Remove leading ./ prefixes and leading /
  while (posix.startsWith('./')) posix = posix.slice(2)
  posix = posix.replace(/^\/+/, '')

  const segments = posix.split('/')
  if (segments.some((seg) => seg === '..')) {
    return {
      valid: false,
      normalized: posix,
      error: 'Path traversal segments ("..") are explicitly forbidden.',
    }
  }

  const normalized = segments.filter((seg) => seg !== '' && seg !== '.').join('/')
  if (!normalized) {
    return { valid: false, normalized: '', error: 'Path resolves to empty after normalization.' }
  }

  return { valid: true, normalized }
}

/**
 * Converts a simplified repo glob pattern (`**`, `*`, `?`) into a strictly anchored RegExp.
 */
export function globToRegExp(pattern: string): RegExp {
  const cleaned = pattern.trim().replace(/\\/g, '/').replace(/\/+/g, '/').replace(/^\/+/, '')
  let regex = '^'
  for (let i = 0; i < cleaned.length; i++) {
    const ch = cleaned[i]
    const next = cleaned[i + 1]
    if (ch === '*' && next === '*') {
      const after = cleaned[i + 2]
      if (after === '/') {
        regex += '(?:.*/)?'
        i += 2
      } else {
        regex += '.*'
        i += 1
      }
    } else if (ch === '*') {
      regex += '[^/]*'
    } else if (ch === '?') {
      regex += '[^/]'
    } else if (/[.+^${}()|[\]\\]/.test(ch)) {
      regex += '\\' + ch
    } else {
      regex += ch
    }
  }
  regex += '$'
  return new RegExp(regex)
}

export function matchesGlobPattern(path: string, pattern: string): boolean {
  const normalizedPattern = pattern.trim()
  if (!normalizedPattern) return false
  // Bare basename patterns like "*.env" should also match nested files like "secrets/prod.env"
  if (!normalizedPattern.includes('/')) {
    const basename = path.split('/').pop() ?? path
    return globToRegExp(normalizedPattern).test(basename)
  }
  return globToRegExp(normalizedPattern).test(path)
}

export function evaluateContractPath(
  contract: { allowedPaths: string[]; forbiddenPaths: string[] },
  proposedPath: string
): PathEvaluationResult {
  const norm = normalizeRepoPath(proposedPath)
  if (!norm.valid) {
    return {
      verdict: 'blocked',
      label: 'DENY',
      reason: norm.error ?? 'Invalid repository path.',
      normalizedPath: norm.normalized,
    }
  }

  const forbiddenMatch = contract.forbiddenPaths.find((pattern) =>
    matchesGlobPattern(norm.normalized, pattern)
  )
  if (forbiddenMatch) {
    return {
      verdict: 'blocked',
      label: 'DENY',
      reason: `Matches forbidden boundary pattern "${forbiddenMatch}".`,
      normalizedPath: norm.normalized,
    }
  }

  const allowedMatch = contract.allowedPaths.find((pattern) =>
    matchesGlobPattern(norm.normalized, pattern)
  )
  if (allowedMatch) {
    return {
      verdict: 'verified',
      label: 'ALLOW',
      reason: `Matches signed allowed path pattern "${allowedMatch}".`,
      normalizedPath: norm.normalized,
    }
  }

  return {
    verdict: 'review',
    label: 'ESCALATE',
    reason: 'Outside declared allowlist; requires human sign-off.',
    normalizedPath: norm.normalized,
  }
}
