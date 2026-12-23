const fs = require('node:fs');
const path = require('node:path');

const projectDirectory = path.join(__dirname, '..');
const read = relativePath =>
  fs.readFileSync(path.join(projectDirectory, relativePath), 'utf8');

describe('Android MainActivity state restoration', () => {
  test('MainActivity installs RNScreensFragmentFactory before super.onCreate', () => {
    const pkg = JSON.parse(read('package.json'));
    expect(pkg.dependencies['react-native-screens']).toBeDefined();

    const mainActivity = read(
      `android/app/src/main/java/com/${pkg.name}/MainActivity.kt`,
    );
    expect(mainActivity).toContain(
      'import com.swmansion.rnscreens.fragment.restoration.RNScreensFragmentFactory',
    );
    const factoryIndex = mainActivity.indexOf(
      'supportFragmentManager.fragmentFactory = RNScreensFragmentFactory()',
    );
    const superOnCreateIndex = mainActivity.indexOf(
      'super.onCreate(savedInstanceState)',
    );
    expect(factoryIndex).toBeGreaterThan(-1);
    expect(superOnCreateIndex).toBeGreaterThan(factoryIndex);
  });
});
