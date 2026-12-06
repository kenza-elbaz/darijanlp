#!/usr/bin/env bash
# Full evaluation campaign (run in Colab with GEMINI_API_KEY and GROQ_API_KEY set).
# ~35-45 min. Paced for free-tier rate limits. Results -> eval/results/*.summary.json
set -u
cd "$(dirname "$0")/.."

echo "== 0. Rebuild the dense index for the current corpus"
python scripts/build_index.py || exit 1

echo "== 1. Remaining retrieval ablations (LLM query analysis x dense / hybrid)"
for rm in dense hybrid; do
  python eval/run_eval.py --name abl_llm_${rm} --retrieval-only --query-mode llm --retrieval-mode $rm \
    --types answer multi_turn not_covered --sleep 4 > eval/results/abl_llm_${rm}.log 2>&1 || echo "FAILED abl_llm_${rm}"
  echo "   done abl_llm_${rm}"
done

echo "== 2. Full end-to-end run (analysis + retrieval + generation), all 150 cases"
python eval/run_eval.py --name full_v1 --sleep ${FULL_SLEEP:-8} ${FULL_ARGS:-} > eval/results/full_v1.log 2>&1 || echo "FAILED full_v1"

echo "== 3. Package"
zip -qr eval_results.zip eval/results data/index
echo "Done -> eval_results.zip"
