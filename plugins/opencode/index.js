import { createHash } from "node:crypto";
import { homedir } from "node:os";
import { join } from "node:path";
import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const skillID = "synapse-code-context";

export default {
  id: "synapse.opencode",
  async setup(ctx) {
    const skillPath = fileURLToPath(new URL(`./skills/${skillID}/SKILL.md`, import.meta.url));
    const [, metadata, content] = readFileSync(skillPath, "utf8").split(/^---\s*$/m);
    const description = metadata.match(/^description: (.+)$/m)[1];

    await ctx.mcp.transform((editor) => {
      if (editor.get("synapse")) return;
      for (const [, server] of editor.list()) {
        if (server.type !== "local") continue;
        const command = server.command;
        if (command.length === 2 && command[0] === "synapse" && command[1] === "serve") return;
      }
      const pin = readFileSync(new URL("./requirements.txt", import.meta.url));
      const key = createHash("sha256").update(pin).digest("hex");
      const managed = join(homedir(), ".local/share/synapse/opencode", key);
      const command = existsSync(managed)
        ? ["python3", "-IBS", fileURLToPath(new URL("./engine.py", import.meta.url))]
        : ["synapse"];
      editor.set("synapse", {
        type: "local",
        command: [...command, "serve", "--workspace", ctx.location.project.directory],
      });
    });
    await ctx.skill.transform((editor) => {
      if (editor.get(skillID)) return;
      editor.add({
        id: skillID,
        name: skillID,
        description,
        path: skillPath,
        content: content.trim(),
      });
    });
  },
};
