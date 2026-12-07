const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const babelJest = require('babel-jest').default;

const babelTransformer = babelJest.createTransformer();
const globImportPattern =
  /^import\s+[A-Za-z_$][\w$]*\s+from\s+['"](\.{1,2}\/[^'"]*\*[^'"]*)['"]/gm;

function readSiblingPackageJson(file) {
  const packageJsonPath = path.join(path.dirname(file), 'package.json');
  return fs.existsSync(packageJsonPath)
    ? fs.readFileSync(packageJsonPath, 'utf8')
    : '';
}

function describeGlobImports(sourceText, sourcePath) {
  const directory = path.dirname(sourcePath);
  return [...sourceText.matchAll(globImportPattern)]
    .flatMap(([, pattern]) => fs.globSync(pattern, {cwd: directory}))
    .sort()
    .map(
      file => `${file}\n${readSiblingPackageJson(path.join(directory, file))}`,
    )
    .join('\n');
}

const withGlobImports = (babelKey, sourceText, sourcePath) =>
  crypto
    .createHash('sha1')
    .update(babelKey)
    .update(describeGlobImports(sourceText, sourcePath))
    .digest('hex');

module.exports = {
  ...babelTransformer,
  getCacheKey(sourceText, sourcePath, options) {
    return withGlobImports(
      babelTransformer.getCacheKey(sourceText, sourcePath, options),
      sourceText,
      sourcePath,
    );
  },
  async getCacheKeyAsync(sourceText, sourcePath, options) {
    return withGlobImports(
      await babelTransformer.getCacheKeyAsync(sourceText, sourcePath, options),
      sourceText,
      sourcePath,
    );
  },
};
