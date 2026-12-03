import argparse
import json
from pathlib import Path
from statistics import median
from time import perf_counter
from analyst import Analyst, LocalModel, ROOT, execute, make_database, rows_equal


def run(model, output):
    cases = json.loads((ROOT/"benchmark.json").read_text(encoding="utf-8"))
    db = make_database()
    analyst = Analyst(db,model,make_database(71))
    result = {}
    for mode in ("single","team","verified"):
        runs = []
        for question,gold in cases:
            before, start_calls = perf_counter(), model.calls
            actual = analyst.run(question,mode)
            gold_result = analyst.execute_both(gold)
            correct = actual["result"] is not None and rows_equal(actual["result"],gold_result)
            runs.append({"question":question,"correct":correct,"abstained":actual["result"] is None,
                         "seconds":round(perf_counter()-before,3),"calls":model.calls-start_calls,
                         "expected":gold_result,"actual":actual})
        result[mode] = {"cases":len(runs),"correct":sum(r["correct"] for r in runs),
                        "abstentions":sum(r["abstained"] for r in runs),
                        "median_seconds":median(r["seconds"] for r in runs),
                        "model_calls":sum(r["calls"] for r in runs),
                        "runs":runs}
        output.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
        print(mode,{k:v for k,v in result[mode].items() if k!="runs"},flush=True)
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--exe",type=Path,required=True)
    parser.add_argument("--model",type=Path,required=True)
    parser.add_argument("--output",type=Path,default=Path("results.json"))
    args=parser.parse_args()
    run(LocalModel(args.exe,args.model),args.output)
