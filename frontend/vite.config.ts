import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { fileURLToPath } from "node:url";
import { resolve } from "node:path";
import { localSessionPlugin } from "./dev/local-session.mjs";

export default defineConfig(({ mode }) => {
  const root = fileURLToPath(new URL("../", import.meta.url));
  const environment = loadEnv(mode, root, "MQTT_");
  const directory = process.env.ASD_DEV_CREDENTIALS_DIR
    ?? resolve(root, environment.MQTT_LOCAL_DIR ?? "infra/mosquitto/local/dev");
  const backendPort = process.env.BACKEND_HOST_PORT || "8002";
  const lanHost = process.env.ASD_LAN_HOST?.trim() || environment.MQTT_BIND_IP?.trim() || "";
  const lanHosts = (process.env.ASD_LAN_HOSTS ?? lanHost)
    .split(",")
    .map(item => item.trim())
    .filter(Boolean);

  return {
    define: { "import.meta.env.VITE_LAN_HOST": JSON.stringify(lanHost) },
    plugins: [
      react(),
      tailwindcss(),
      localSessionPlugin({
        credentialsFile: resolve(directory, "backend.env"),
        pwaDirectory: resolve(root, 'infra/pwa/local'),
        backendUrl: `http://127.0.0.1:${backendPort}`,
        lanHost,
        lanHosts,
      }),
    ],
    server: {
      host: "0.0.0.0",
      port: 5173,
      strictPort: true,
      allowedHosts: ["localhost", "127.0.0.1", ...lanHosts],
      proxy: {
        "/api/v1": {
          target: `http://127.0.0.1:${backendPort}`,
          ws: true,
          changeOrigin: false,
        },
      },
      fs: {
        allow: [fileURLToPath(new URL("./", import.meta.url))],
        deny: [".env", ".env.*", "**/*.{crt,pem}", "**/.git/**", "**/network_config.h", "**/infra/mosquitto/local/**"],
      },
    },
  };
});
