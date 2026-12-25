// Takes a call from the website the way a visitor would, in a real (headless) Chrome with a fake microphone.
//   docker run --rm -v "$PWD":/work -w /work -e SITE=http://46.62.175.121 mcr.microsoft.com/playwright:v1.49.0-jammy \
//     sh -c "npm i playwright@1.49.0 >/dev/null 2>&1 && node test_browser_call.js"
// Browsers refuse the microphone on a plain http address, except on localhost. So the test reaches
// the site through a small local relay: the page then runs on http://localhost, which is trusted.
const net = require("net");
const { chromium } = require("playwright");

const TARGET = new URL(process.env.SITE || "http://46.62.175.121");
const SITE = "http://localhost:8089";
net.createServer(client => {
  const upstream = net.connect(Number(TARGET.port) || 80, TARGET.hostname);
  client.pipe(upstream).pipe(client);
  client.on("error", () => upstream.destroy());
  upstream.on("error", () => client.destroy());
}).listen(8089, "127.0.0.1");

(async () => {
  const browser = await chromium.launch({
    args: [
      "--use-fake-device-for-media-stream",
      "--use-fake-ui-for-media-stream",
      "--autoplay-policy=no-user-gesture-required",
    ],
  });
  const page = await browser.newPage();
  page.on("pageerror", error => console.log("PAGE ERROR:", error.message));
  page.on("console", message => { if (message.type() === "error") console.log("PAGE CONSOLE:", message.text()); });
  await page.goto(SITE + "/");
  await page.evaluate(() => localStorage.setItem("lang", "en"));
  await page.reload();
  await page.waitForSelector("#scams button");
  await page.click("#scams button");                      // first scam's Call button
  console.log("popup has QR code:", await page.locator("#qr svg").count() === 1);
  await page.click("#inBrowser");                         // Continue in browser
  try {
    await page.waitForFunction(() => document.getElementById("callState").textContent === "Call in progress", null, { timeout: 30000 });
  } catch (error) {
    console.log("NOT CONNECTED:", await page.evaluate(() => [document.getElementById("callState").textContent, document.getElementById("callHint").textContent, window.isSecureContext].join(" | ")));
    process.exit(1);
  }
  console.log("call connected");
  await page.waitForTimeout(15000);
  const seen = await page.evaluate(() => ({
    state: document.getElementById("callState").textContent,
    timer: document.getElementById("timer").textContent,
    sampleRows: document.querySelectorAll("#sample tr").length,
    secondsOfScammerAudioPlayed: Math.round(call.playAt * 10) / 10,
    browserAudioRate: call.audio.sampleRate,
  }));
  console.log(JSON.stringify(seen));
  await page.click("#hangup");
  await page.waitForTimeout(1500);
  console.log("after hang up:", await page.evaluate(() => document.getElementById("callState").textContent));
  await browser.close();
  if (seen.secondsOfScammerAudioPlayed < 3 || seen.sampleRows < 3) {
    console.log("FAILED");
    process.exit(1);
  }
  console.log("browser call test passed");
  process.exit(0);
})();
