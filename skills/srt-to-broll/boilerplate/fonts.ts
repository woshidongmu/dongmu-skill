import { loadFont as loadNotoSansSC } from "@remotion/google-fonts/NotoSansSC";
import { loadFont as loadJetBrainsMono } from "@remotion/google-fonts/JetBrainsMono";

const noto = loadNotoSansSC("normal", {
  weights: ["400", "500", "700", "900"],
});

const mono = loadJetBrainsMono("normal", {
  weights: ["500", "700"],
});

export const fonts = {
  sans: noto.fontFamily,
  mono: mono.fontFamily,
};

export const waitForFonts = async () => {
  await Promise.all([noto.waitUntilDone(), mono.waitUntilDone()]);
};
