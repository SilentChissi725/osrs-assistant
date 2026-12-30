import { isAlive } from "./heartbeat.js";

process.exit(isAlive() ? 0 : 1);
