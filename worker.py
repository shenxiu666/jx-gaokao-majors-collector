import argparse, json, random, time, urllib.error, urllib.request
from pathlib import Path

HDR = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Referer': 'https://www.gaokao.cn/',
    'Origin': 'https://www.gaokao.cn',
}

class IPBurnedError(RuntimeError):
    pass

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--shard', type=int, required=True)
    ap.add_argument('--total', type=int, default=10)
    args = ap.parse_args()

    all_sids = json.loads(Path('tasks_remaining.json').read_text(encoding='utf-8'))
    my_sids = all_sids[args.shard :: args.total]
    out_path = Path(f'shard_{args.shard}.jsonl')
    err_path = Path(f'shard_{args.shard}_errors.txt')

    last_req_ts, rl_hits, req_n, rows_n, err_n = 0.0, 0, 0, 0, 0
    consec_1069 = 0

    def fetch_paced(url, timeout=14, retries=4):
        nonlocal last_req_ts, rl_hits, consec_1069
        last_err = None
        for attempt in range(retries):
            wait = (last_req_ts + random.uniform(1.1, 1.5)) - time.time()
            if wait > 0:
                time.sleep(wait)
            last_req_ts = time.time()
            try:
                req = urllib.request.Request(url, headers=HDR)
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    d = json.loads(resp.read().decode('utf-8'))
                code = str(d.get('code', ''))
                if code == '0000':
                    consec_1069 = 0
                    return d
                if code == '1090':
                    raise RuntimeError('code=1090')
                rl_hits += 1
                consec_1069 += 1
                if consec_1069 >= 5:
                    raise IPBurnedError(f'IP burned (consec_1069={consec_1069}, last={code})')
                cool = min(60, 18 + attempt * 14 + random.uniform(1, 4))
                print(f'  [RL] shard={args.shard} code={code} consec={consec_1069} cool={cool:.0f}s', flush=True)
                time.sleep(cool)
                last_err = RuntimeError(f'code={code}')
            except IPBurnedError:
                raise
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    consec_1069 = 0
                    return {'code': '0000', 'data': {'item': [], 'numFound': 0}}
                time.sleep(min(30, 6 * (attempt + 1)))
                last_err = e
            except Exception as e:
                if 'code=1090' in str(e):
                    raise
                time.sleep(min(20, 4 * (attempt + 1)))
                last_err = e
        raise last_err

    print(f'[START] shard={args.shard}/{args.total} | sids={len(my_sids)}', flush=True)
    t0 = time.time()
    burned = False
    with out_path.open('w', encoding='utf-8') as fout, err_path.open('w', encoding='utf-8') as ferr:
        for idx, sid in enumerate(my_sids, 1):
            if burned:
                ferr.write(f'{sid}\tIP_BURNED_SKIPPED\n')
                err_n += 1
                continue
            try:
                page, sid_rows = 1, 0
                while True:
                    u = f'https://api.zjzw.cn/web/api/?local_batch_id=&local_province_id=36&local_type_id=&page={page}&school_id={sid}&size=20&special_group=&uri=apidata/api/gk/score/special&year='
                    d = fetch_paced(u)
                    req_n += 1
                    data = d.get('data')
                    if not isinstance(data, dict):
                        break
                    items = data.get('item') or []
                    if not items:
                        break
                    min_yr = 9999
                    for it in items:
                        try: y = int(it.get('year') or 0)
                        except Exception: y = 0
                        if y > 0: min_yr = min(min_yr, y)
                        if 2021 <= y <= 2025:
                            it['_q_year'] = y
                            it['_q_sid'] = sid
                            it['_q_tid'] = ''
                            it['_q_bid'] = ''
                            fout.write(json.dumps(it, ensure_ascii=False, separators=(',', ':')) + '\n')
                            sid_rows += 1
                    nf = int(data.get('numFound') or 0)
                    if min_yr < 2021 or page * 20 >= nf or page >= 80:
                        break
                    page += 1
                fout.flush()
                rows_n += sid_rows
                if idx % 15 == 0 or idx == len(my_sids):
                    print(f'  [PROG] shard={args.shard} {idx}/{len(my_sids)} rows={rows_n} req={req_n} rl={rl_hits} err={err_n} elapsed={(time.time()-t0)/60:.1f}m', flush=True)
            except IPBurnedError as e:
                burned = True
                err_n += 1
                ferr.write(f'{sid}\t{e}\n')
                ferr.flush()
                print(f'  [BURN-EXIT] shard={args.shard} at {idx}/{len(my_sids)} ({sid}): {e}', flush=True)
            except Exception as e:
                err_n += 1
                ferr.write(f'{sid}\t{e}\n')
                ferr.flush()
                print(f'  [ERR] shard={args.shard} sid={sid}: {e}', flush=True)

    print(f'[DONE] shard={args.shard} | sids={len(my_sids)} | rows={rows_n} | req={req_n} | rl={rl_hits} | err={err_n} | burned={burned}', flush=True)

if __name__ == '__main__':
    main()
