"use client";

import React, { useState } from "react";
import { Check, Copy, KeyRound, X } from "lucide-react";

interface McpSetupModalProps {
  isOpen: boolean;
  onClose: () => void;
  mcpEndpoint: string;
  mcpToken: string | null;
  userEmail?: string;
}

export function McpSetupModal({
  isOpen,
  onClose,
  mcpEndpoint,
  mcpToken,
  userEmail,
}: McpSetupModalProps) {
  const [copiedField, setCopiedField] = useState<string | null>(null);

  if (!isOpen) return null;

  const copyText = async (key: string, text: string) => {
    await navigator.clipboard.writeText(text);
    setCopiedField(key);
    setTimeout(() => setCopiedField(null), 1800);
  };

  const tokenDisplay = mcpToken || "Sign in with Google to generate your user-scoped MCP Bearer token";

  const claudeConfig = JSON.stringify(
    {
      mcpServers: {
        "shared-calendar": {
          command: "python",
          args: ["-m", "app.mcp.stdio"],
          cwd: "<path-to-repo>/backend",
          env: {
            BACKEND_API_URL: mcpEndpoint.replace(/\/mcp$/, ""),
            MCP_BEARER_TOKEN: mcpToken || "<YOUR_MCP_TOKEN>",
            DEFAULT_TIMEZONE: "Asia/Kolkata",
          },
        },
      },
    },
    null,
    2
  );

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-sm">
      <div className="w-full max-w-2xl rounded-2xl border border-slate-200 bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-100 px-6 py-4">
          <div className="flex items-center gap-2.5">
            <KeyRound className="h-5 w-5 text-indigo-600" />
            <h2 className="text-lg font-semibold text-slate-900">
              AI Skill &amp; MCP Server Connection
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="max-h-[75vh] space-y-4 overflow-y-auto px-6 py-5 text-sm text-slate-700">
          <p className="text-xs leading-relaxed text-slate-600">
            Voice and natural-language commands run inside{" "}
            <strong>Google Gemini (gemini.google.com)</strong> or{" "}
            <strong>Claude Desktop / claude.ai</strong> using this MCP endpoint and your
            user-scoped Bearer token ({userEmail || "sign in first"}).
          </p>

          <div>
            <div className="mb-1 flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wide text-slate-600">
                Streamable HTTP MCP Endpoint (Gemini / claude.ai)
              </span>
              <button
                type="button"
                onClick={() => copyText("endpoint", mcpEndpoint)}
                className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 hover:text-blue-700"
              >
                {copiedField === "endpoint" ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                {copiedField === "endpoint" ? "Copied" : "Copy URL"}
              </button>
            </div>
            <code className="block rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2 font-mono text-xs text-slate-900">
              {mcpEndpoint}
            </code>
          </div>

          <div>
            <div className="mb-1 flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wide text-slate-600">
                User-Scoped Bearer Token
              </span>
              {mcpToken && (
                <button
                  type="button"
                  onClick={() => copyText("token", mcpToken)}
                  className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 hover:text-blue-700"
                >
                  {copiedField === "token" ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                  {copiedField === "token" ? "Copied" : "Copy Token"}
                </button>
              )}
            </div>
            <code className="block break-all rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2 font-mono text-xs text-slate-900">
              {tokenDisplay}
            </code>
          </div>

          <div>
            <div className="mb-1 flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wide text-slate-600">
                Claude Desktop Config (claude_desktop_config.json)
              </span>
              <button
                type="button"
                onClick={() => copyText("claude", claudeConfig)}
                className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 hover:text-blue-700"
              >
                {copiedField === "claude" ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                {copiedField === "claude" ? "Copied" : "Copy JSON"}
              </button>
            </div>
            <pre className="overflow-x-auto rounded-xl border border-slate-200 bg-slate-900 p-3.5 font-mono text-xs text-slate-100">
              {claudeConfig}
            </pre>
          </div>
        </div>

        <div className="flex justify-end border-t border-slate-100 px-6 py-3.5">
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
          >
            Done
          </button>
        </div>
      </div>
    </div>
  );
}
