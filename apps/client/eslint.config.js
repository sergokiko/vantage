import js from '@eslint/js';
import boundaries from 'eslint-plugin-boundaries';
import reactHooks from 'eslint-plugin-react-hooks';
import reactRefresh from 'eslint-plugin-react-refresh';
import globals from 'globals';
import tseslint from 'typescript-eslint';

// Layers mirror the backend: view → app → domain ← core; i12e implements app ports; root wires.
const layers = [
  { type: 'core', pattern: 'src/core/**' },
  { type: 'domain', pattern: 'src/domain/**' },
  { type: 'app', pattern: 'src/app/**' },
  { type: 'i12e', pattern: 'src/i12e/**' },
  { type: 'view', pattern: 'src/view/**' },
  { type: 'root', pattern: 'src/root/**' },
];

/** Which layer may import which. */
const allowed = {
  core: ['core'],
  domain: ['core', 'domain'],
  app: ['core', 'domain', 'app'],
  i12e: ['core', 'domain', 'app', 'i12e'],
  view: ['core', 'domain', 'app', 'view'],
  root: ['core', 'domain', 'app', 'i12e', 'view', 'root'],
};
const element = (type) => ({ element: { type } });
const policies = Object.entries(allowed).map(([from, to]) => ({
  from: element(from),
  allow: to.map((t) => ({ to: element(t) })),
}));

export default tseslint.config(
  { ignores: ['dist', 'coverage', 'src/domain/contract.gen.ts', 'eslint.config.js'] },
  js.configs.recommended,
  ...tseslint.configs.strictTypeChecked,
  {
    languageOptions: {
      globals: globals.browser,
      parserOptions: { projectService: true, tsconfigRootDir: import.meta.dirname },
    },
    plugins: { 'react-hooks': reactHooks, 'react-refresh': reactRefresh, boundaries },
    settings: {
      'boundaries/elements': layers,
      'import/resolver': { typescript: { project: './tsconfig.json' } },
    },
    rules: {
      ...reactHooks.configs.recommended.rules,
      '@typescript-eslint/restrict-template-expressions': ['error', { allowNumber: true }],
      '@typescript-eslint/no-confusing-void-expression': 'off',
      // zustand actions are arrow functions; selecting them is safe
      '@typescript-eslint/unbound-method': 'off',
      // with noUncheckedIndexedAccess, `!` after a bounds-checked index is the idiomatic escape hatch
      '@typescript-eslint/no-non-null-assertion': 'off',
      'boundaries/dependencies': ['error', { default: 'disallow', policies }],
    },
  },
  {
    // Cesium's constructor-option types accept plain objects where they declare classes.
    files: ['src/i12e/cesium/**'],
    rules: { '@typescript-eslint/no-unsafe-class-instance-assignment': 'off' },
  },
  {
    files: ['src/view/**/*.tsx'],
    rules: { 'react-refresh/only-export-components': ['warn', { allowConstantExport: true }] },
  },
  {
    files: ['**/*.test.{ts,tsx}', '**/__mock__/**', 'vitest.setup.ts', 'vite.config.ts'],
    rules: { 'boundaries/dependencies': 'off' },
  },
);
