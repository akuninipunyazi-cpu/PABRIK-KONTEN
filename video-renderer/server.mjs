import {execFile} from "node:child_process";
import {createReadStream, promises as fs} from "node:fs";
import {tmpdir} from "node:os";
import path from "node:path";
import {randomUUID} from "node:crypto";
import {promisify} from "node:util";
import express from "express";
import {bundle} from "@remotion/bundler";
import {renderMedia, selectComposition} from "@remotion/renderer";

const run = promisify(execFile);
const app = express();
app.use(express.json({limit: "2mb"}));
const port = Number(process.env.PORT || 8080);
const token = process.env.VIDEO_RENDERER_TOKEN || "";
const entryPoint = path.resolve("src/index.jsx");
let serveUrlPromise;

app.get("/health", (_request, response) => response.json({status: "ok"}));

app.post("/render", async (request, response) => {
  if (!token || request.get("authorization") !== `Bearer ${token}`) {
    return response.status(401).json({detail: "Unauthorized"});
  }
  const input = request.body;
  if (!input || !Array.isArray(input.scenes) || input.scenes.length === 0 || input.scenes.length > 30) {
    return response.status(422).json({detail: "A valid scene list is required"});
  }
  const workDir = path.join(tmpdir(), `pabrik-render-${randomUUID()}`);
  const outputPath = path.join(workDir, "video.mp4");
  try {
    await fs.mkdir(workDir, {recursive: true});
    serveUrlPromise ||= bundle({entryPoint});
    const serveUrl = await serveUrlPromise;
    const props = {
      scenes: input.scenes,
      fps: input.fps,
      width: input.width,
      height: input.height,
      palette: input.palette,
      font_style: input.font_style,
      brand_name: input.brand_name
    };
    const composition = await selectComposition({serveUrl, id: "VerticalVideo", inputProps: props});
    await renderMedia({
      composition,
      serveUrl,
      codec: "h264",
      outputLocation: outputPath,
      inputProps: props,
      concurrency: 2,
      chromiumOptions: {disableWebSecurity: false},
    });
    const {stdout} = await run("ffprobe", [
      "-v", "error", "-show_entries",
      "format=format_name,duration:stream=codec_type,width,height,r_frame_rate,avg_frame_rate",
      "-of", "json", outputPath
    ]);
    const probe = JSON.parse(stdout);
    const video = (probe.streams || []).find((stream) => stream.codec_type === "video");
    const audio = (probe.streams || []).some((stream) => stream.codec_type === "audio");
    const [numerator, denominator] = String(video?.avg_frame_rate || video?.r_frame_rate || "0/1").split("/").map(Number);
    const metadata = {
      container: (probe.format?.format_name || "").split(",").includes("mp4") ? "mp4" : probe.format?.format_name,
      duration_seconds: Number(probe.format?.duration || 0),
      width: Number(video?.width || 0),
      height: Number(video?.height || 0),
      fps: denominator ? numerator / denominator : 0,
      has_audio: audio,
      file_size: (await fs.stat(outputPath)).size,
    };
    const encoded = Buffer.from(JSON.stringify(metadata)).toString("base64url");
    response.set({"Content-Type": "video/mp4", "Content-Disposition": "attachment; filename=production.mp4", "X-Render-Metadata": encoded});
    const stream = createReadStream(outputPath);
    stream.on("close", () => fs.rm(workDir, {recursive: true, force: true}).catch(() => {}));
    stream.on("error", () => fs.rm(workDir, {recursive: true, force: true}).catch(() => {}));
    return stream.pipe(response);
  } catch (error) {
    await fs.rm(workDir, {recursive: true, force: true});
    console.error("video_render_failed", error?.name || "Error");
    return response.status(500).json({detail: "Video render failed"});
  }
});

app.listen(port, "0.0.0.0", () => console.log(`video renderer listening on ${port}`));
