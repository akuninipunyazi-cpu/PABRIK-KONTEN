import React from "react";
import {
  Audio,
  Composition,
  Easing,
  Sequence,
  interpolate,
  registerRoot,
  spring,
  useCurrentFrame,
  useVideoConfig
} from "remotion";

const palettes = {
  CYAN: {background: "#101522", foreground: "#f7fafc", muted: "#c4cedb", accent: "#58d6c1"},
  AMBER: {background: "#1b1512", foreground: "#fffaf0", muted: "#e5c9a3", accent: "#f2b84b"},
  LIME: {background: "#111c19", foreground: "#f5fff4", muted: "#c7d6cb", accent: "#a9e34b"},
  PURPLE: {background: "#171222", foreground: "#fff8ff", muted: "#d3c3da", accent: "#df91ed"}
};

const fontFamilies = {
  SANS: "Arial, sans-serif",
  EDITORIAL: "Georgia, serif",
  MONO: "'DejaVu Sans Mono', monospace"
};

function backgroundStyle(name, colors) {
  if (name === "WARM_GRADIENT") {
    return {background: `radial-gradient(circle at 85% 18%, ${colors.accent}88 0, transparent 35%), linear-gradient(145deg, #1c1715, #643f28)`};
  }
  if (name === "TEAL_GRID") {
    return {backgroundColor: "#102329", backgroundImage: `linear-gradient(${colors.accent}18 1px, transparent 1px), linear-gradient(90deg, ${colors.accent}18 1px, transparent 1px), radial-gradient(circle at 80% 20%, ${colors.accent}66, transparent 40%)`, backgroundSize: "68px 68px, 68px 68px, auto"};
  }
  if (name === "PAPER") {
    return {background: `radial-gradient(circle at 90% 15%, ${colors.accent}44 0, transparent 34%), linear-gradient(145deg, #f5eedf, #ded2bb)`};
  }
  return {background: `radial-gradient(circle at 85% 20%, ${colors.accent}66 0, transparent 35%), linear-gradient(145deg, ${colors.background}, #26395f)`};
}

function tokenColor(token, colors, background) {
  if (token === "ACCENT") return colors.accent;
  if (token === "MUTED") return colors.muted;
  if (token === "BACKGROUND") return background;
  return colors.foreground;
}

function RemotionElement({element, colors, fontStyle, fps}) {
  const frame = useCurrentFrame();
  const {width, height} = useVideoConfig();
  const progress = element.animation === "NONE"
    ? 1
    : spring({frame: Math.max(0, frame - element.delay_frames), fps, config: {damping: 20, stiffness: 110}});
  let translateX = 0;
  let translateY = 0;
  let scale = 1;
  if (element.animation === "FADE_UP") translateY = (1 - progress) * 48;
  if (element.animation === "SLIDE_LEFT") translateX = (1 - progress) * 72;
  if (element.animation === "SCALE_IN") scale = 0.72 + progress * 0.28;

  const left = width * element.x_percent / 100;
  const top = height * element.y_percent / 100;
  const boxWidth = width * element.width_percent / 100;
  const boxHeight = height * element.height_percent / 100;
  const opacity = element.animation === "NONE" ? element.opacity : element.opacity * progress;
  const baseStyle = {
    position: "absolute",
    left,
    top,
    width: boxWidth,
    minHeight: element.kind === "TEXT" ? boxHeight : undefined,
    height: element.kind === "TEXT" ? undefined : boxHeight,
    opacity,
    transform: `translate(${translateX}px, ${translateY}px) scale(${scale}) rotate(${element.rotation_degrees}deg)`,
    transformOrigin: "center",
    zIndex: 2
  };

  if (element.kind === "TEXT") {
    const color = tokenColor(element.color, colors, colors.background);
    return <div style={{...baseStyle, color, fontFamily: fontFamilies[fontStyle], fontSize: element.font_size, fontWeight: element.font_weight, lineHeight: 1.08, textAlign: element.align.toLowerCase(), overflowWrap: "anywhere", textShadow: "0 6px 24px #0006"}}>{element.text}</div>;
  }

  const fill = tokenColor(element.color, colors, "transparent");
  const shapeStyle = element.kind === "LINE"
    ? {...baseStyle, height: Math.max(4, boxHeight), background: fill, borderRadius: 8}
    : element.kind === "CIRCLE"
      ? {...baseStyle, width: Math.min(boxWidth, boxHeight), height: Math.min(boxWidth, boxHeight), background: fill, borderRadius: "50%"}
      : {...baseStyle, background: fill, borderRadius: 22};
  return <div style={shapeStyle} />;
}

function Scene({scene, sceneIndex, palette, fontStyle, brandName, fps}) {
  const frame = useCurrentFrame();
  const {width, height} = useVideoConfig();
  const colors = palettes[palette] || palettes.CYAN;
  const sceneDesign = scene.composition;
  const transitionFrames = sceneDesign.transition_frames;
  const transitionProgress = transitionFrames === 0
    ? 1
    : interpolate(frame, [0, transitionFrames], [0, 1], {easing: Easing.out(Easing.cubic), extrapolateLeft: "clamp", extrapolateRight: "clamp"});
  const opacity = sceneDesign.transition_in === "FADE" ? transitionProgress : 1;
  const scale = sceneDesign.transition_in === "ZOOM" ? 0.96 + transitionProgress * 0.04 : 1;

  return (
    <div style={{width, height, position: "relative", overflow: "hidden", color: colors.foreground, ...backgroundStyle(sceneDesign.background, colors), opacity, transform: `scale(${scale})`}}>
      {sceneDesign.elements.map((element, index) => (
        <RemotionElement key={`${sceneIndex}-${index}`} element={element} colors={colors} fontStyle={fontStyle} fps={fps} />
      ))}
      <div style={{position: "absolute", left: 70, right: 70, bottom: 190, minHeight: 100, padding: "22px 30px", borderRadius: 22, background: "#080b11dd", border: `2px solid ${colors.accent}88`, display: "flex", alignItems: "center", justifyContent: "center", textAlign: "center", fontFamily: fontFamilies[fontStyle], fontSize: 42, lineHeight: 1.2, fontWeight: 700, zIndex: 5}}>
        {scene.subtitles.filter((cue) => frame >= cue.start_frame && frame < cue.end_frame).slice(0, 1).map((cue) => <span key={cue.start_frame}>{cue.text}</span>)}
      </div>
      {brandName ? <div style={{position: "absolute", right: 82, bottom: 85, color: `${colors.foreground}99`, fontSize: 24, letterSpacing: 3, fontFamily: fontFamilies[fontStyle], zIndex: 5}}>{brandName} · {String(sceneIndex + 1).padStart(2, "0")}</div> : null}
      {scene.audio_url ? <Audio src={scene.audio_url} /> : null}
    </div>
  );
}

function VerticalVideo({scenes = [], fps = 30, width = 1080, height = 1920, palette = "CYAN", font_style = "SANS", brand_name = "Pabrik Konten"}) {
  const {width: compositionWidth, height: compositionHeight} = useVideoConfig();
  let cursor = 0;
  return (
    <div style={{width: compositionWidth || width, height: compositionHeight || height, background: "#101522"}}>
      {scenes.map((scene, index) => {
        const from = cursor;
        cursor += scene.duration_frames;
        return (
          <Sequence key={scene.index} from={from} durationInFrames={scene.duration_frames}>
            <Scene scene={scene} sceneIndex={index} palette={palette} fontStyle={font_style} brandName={brand_name} fps={fps} />
          </Sequence>
        );
      })}
    </div>
  );
}

export function RemotionRoot() {
  return (
    <Composition
      id="VerticalVideo"
      component={VerticalVideo}
      durationInFrames={30}
      fps={30}
      width={1080}
      height={1920}
      defaultProps={{scenes: [], fps: 30, width: 1080, height: 1920, palette: "CYAN", font_style: "SANS", brand_name: "Pabrik Konten"}}
      calculateMetadata={({props}) => ({
        durationInFrames: Math.max(1, props.scenes.reduce((total, scene) => total + scene.duration_frames, 0)),
        fps: props.fps,
        width: props.width,
        height: props.height
      })}
    />
  );
}

registerRoot(RemotionRoot);
