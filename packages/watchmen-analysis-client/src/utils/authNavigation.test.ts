import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { isAuthPage, rememberReturnPath, sanitizeReturnPath, takeReturnPath } from '@/utils/authNavigation';

const createSessionStorage = (): Storage => {
  const data = new Map<string, string>();
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => {
      data.set(key, value);
    },
    removeItem: (key: string) => {
      data.delete(key);
    },
    clear: () => data.clear(),
    key: () => null,
    length: 0,
  } as Storage;
};

describe('sanitizeReturnPath', () => {
  it('keeps an in-app path, including its query string and hash', () => {
    expect(sanitizeReturnPath('/metrics/management?metric_id=7#details')).toBe('/metrics/management?metric_id=7#details');
  });

  it.each([
    ['an absolute url', 'https://evil.example/'],
    ['a protocol-relative url', '//evil.example/'],
    ['a backslash variant', '/\\evil.example'],
    ['a relative path', 'metrics'],
    ['an empty value', ''],
    ['nothing', undefined],
  ])('falls back to the home page for %s', (_label, path) => {
    expect(sanitizeReturnPath(path)).toBe('/');
  });

  it.each(['/login', '/login?x=1', '/saml/callback', '/oidc/callback'])('never returns to the sign-in page %s', (path) => {
    expect(sanitizeReturnPath(path)).toBe('/');
  });
});

describe('isAuthPage', () => {
  it('recognises the login page and both SSO callback pages', () => {
    expect(isAuthPage('/login')).toBe(true);
    expect(isAuthPage('/saml/callback')).toBe(true);
    expect(isAuthPage('/oidc/callback')).toBe(true);
    expect(isAuthPage('/login/help')).toBe(false);
    expect(isAuthPage('/metrics/management')).toBe(false);
  });
});

describe('return path storage', () => {
  beforeEach(() => {
    vi.stubGlobal('sessionStorage', createSessionStorage());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('hands back the remembered path exactly once', () => {
    rememberReturnPath('/metrics/management');

    expect(takeReturnPath()).toBe('/metrics/management');
    expect(takeReturnPath()).toBe('/');
  });

  it('keeps the latest of several remembered paths', () => {
    rememberReturnPath('/metrics/management');
    rememberReturnPath('/metrics/lineage');

    expect(takeReturnPath()).toBe('/metrics/lineage');
  });

  it('does not remember a page of the sign-in flow', () => {
    rememberReturnPath('/saml/callback');

    expect(takeReturnPath()).toBe('/');
  });
});
