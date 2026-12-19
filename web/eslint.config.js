import js from '@eslint/js';
import globals from 'globals';
import jsxA11y from 'eslint-plugin-jsx-a11y';
import reactHooks from 'eslint-plugin-react-hooks';
import tseslint from 'typescript-eslint';

const typed = [...tseslint.configs.strictTypeChecked, ...tseslint.configs.stylisticTypeChecked].map(
  (config) => ({ ...config, files: ['**/*.{ts,tsx}'] }),
);

export default tseslint.config(
  { ignores: ['dist', 'coverage', 'public', 'src/lib/api/schema.gen.ts'] },
  js.configs.recommended,
  ...typed,
  { ...jsxA11y.flatConfigs.strict, files: ['**/*.{ts,tsx}'] },
  { ...reactHooks.configs.flat.recommended, files: ['**/*.{ts,tsx}'] },
  {
    files: ['**/*.{ts,tsx}'],
    languageOptions: {
      globals: globals.browser,
      parserOptions: { projectService: true, tsconfigRootDir: import.meta.dirname },
    },
    rules: {
      '@typescript-eslint/restrict-template-expressions': ['error', { allowNumber: true }],
      '@typescript-eslint/consistent-type-definitions': ['error', 'interface'],
      // CSP forbids inline script and the threat model bans raw HTML injection.
      'no-restricted-syntax': [
        'error',
        {
          selector: "JSXAttribute[name.name='dangerouslySetInnerHTML']",
          message: 'Not allowed (threat model H-1).',
        },
      ],
    },
  },
);
