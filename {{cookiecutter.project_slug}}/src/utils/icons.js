import FontAwesome_ttf from '@react-native-vector-icons/fontawesome/fonts/FontAwesome.ttf';
import icomoon from '../assets/fonts/icomoon/icomoon.ttf';

const IconsCSS = `
@font-face {
  src: url(${FontAwesome_ttf});
  font-family: FontAwesome;
}
@font-face {
  src: url(${icomoon});
  font-family: icomoon;
}
`;

const style = document.createElement('style');
style.type = 'text/css';
if (style.styleSheet) {
  style.styleSheet.cssText = IconsCSS;
} else {
  style.appendChild(document.createTextNode(IconsCSS));
}

document.head.appendChild(style);
