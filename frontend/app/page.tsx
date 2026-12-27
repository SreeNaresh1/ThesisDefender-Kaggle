"use client";

import { useState } from "react";
import { useAnalysis } from "../hooks/useAnalysis";
import { ByokConfig } from "../lib/types";
import Hero from "../components/Hero";
import InputSection from "../components/InputSection";
import ProgressSection from "../components/ProgressSection";
import ResultsSection from "../components/ResultsSection";

export default function Home() {
  const [byok, setByok] = useState<ByokConfig>({
    provider: "gemini",
    apiKey: "",
    modelName: "",
  });

  const {
    phase,
    jobStatus,
    currentStep,
    currentStepLabel,
    result,
    error,
    analyze,
    reset,
  } = useAnalysis();

  const handleAnalyze = (argument: string) => {
    analyze(argument, byok.apiKey.trim() ? byok : null);
  };

  const isQuotaError =
    !!error && /rate limit|quota|resource_exhausted|429/i.test(error);

  return (
    <main className="min-h-screen max-w-4xl mx-auto px-4 py-12 flex flex-col gap-8">
      {phase === "idle" && (
        <>
          <Hero />
          <InputSection
            onSubmit={handleAnalyze}
            isLoading={false}
            byok={byok}
            onByokChange={setByok}
          />
        </>
      )}

      {(phase === "submitting" || phase === "polling") && (
        <>
          <InputSection
            onSubmit={() => {}}
            isLoading={true}
            byok={byok}
            onByokChange={setByok}
          />
          <ProgressSection
            currentStep={currentStep}
            currentStepLabel={currentStepLabel}
            jobStatus={jobStatus || "pending"}
          />
        </>
      )}

      {phase === "complete" && result && (
        <>
          <ResultsSection result={result} />
          <div className="flex justify-center mt-12 mb-12">
            <button
              onClick={reset}
              className="font-sans font-semibold text-ink bg-amber hover:bg-amber/90 py-4 px-8 transition-colors uppercase text-sm"
              style={{
                borderRadius: "4px",
                letterSpacing: "0.08em"
              }}
            >
              Analyze Another Argument
            </button>
          </div>
        </>
      )}

      {phase === "error" && (
        <div className="bg-red-dim border border-red text-red p-6 rounded-lg text-center mt-12">
          <h2 className="text-xl font-semibold mb-2">Analysis Failed</h2>
          <p className="mb-4">{error}</p>
          {isQuotaError && !byok.apiKey.trim() && (
            <p className="text-xs font-mono text-ghost mb-4">
              Shared quota may be exhausted. Click Try Again and expand{" "}
              <span className="text-amber">Use your own API key (optional)</span> to continue with a free Gemini, Groq, or OpenRouter key.
            </p>
          )}
          <button
            onClick={reset}
            className="bg-red text-white hover:bg-red-dim font-medium py-2 px-6 rounded-lg transition-colors"
          >
            Try Again
          </button>
        </div>
      )}
    </main>
  );
}
