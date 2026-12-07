const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const transformer = require('./jestGlobTransformer');

const registrySource = "import mods from './*/index.js';\n";

function createRegistry() {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'glob-registry-'));
  const indexPath = path.join(directory, 'index.js');
  fs.writeFileSync(indexPath, registrySource);
  const options = {
    config: {cwd: path.join(__dirname, '..'), rootDir: directory},
    configString: '{}',
    instrument: false,
  };
  return {
    directory,
    cacheKey: () => transformer.getCacheKey(registrySource, indexPath, options),
    cacheKeyAsync: () =>
      transformer.getCacheKeyAsync(registrySource, indexPath, options),
    addModule(name, packageJson) {
      fs.mkdirSync(path.join(directory, name));
      fs.writeFileSync(path.join(directory, name, 'index.js'), '');
      if (packageJson) {
        fs.writeFileSync(
          path.join(directory, name, 'package.json'),
          JSON.stringify(packageJson),
        );
      }
    },
  };
}

describe('glob import cache key', () => {
  let registry;
  beforeEach(() => {
    registry = createRegistry();
  });
  afterEach(() => {
    fs.rmSync(registry.directory, {recursive: true, force: true});
  });

  test('changes when a matching folder is added', async () => {
    const before = registry.cacheKey();
    registry.addModule('Home');
    expect(registry.cacheKey()).not.toBe(before);
    expect(await registry.cacheKeyAsync()).toBe(registry.cacheKey());
  });

  test('changes when a matched folder renames its package', () => {
    registry.addModule('Home', {name: 'Home'});
    const before = registry.cacheKey();
    fs.writeFileSync(
      path.join(registry.directory, 'Home', 'package.json'),
      JSON.stringify({name: 'Start'}),
    );
    expect(registry.cacheKey()).not.toBe(before);
  });

  test('stays the same when nothing the glob matches has changed', () => {
    registry.addModule('Home');
    expect(registry.cacheKey()).toBe(registry.cacheKey());
  });
});
