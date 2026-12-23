import argparse
import json
import random
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')

HDR = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Referer': 'https://www.gaokao.cn/',
    'Origin': 'https://www.gaokao.cn',
}


class IPBurnedError(RuntimeError):
    pass


def fetch_cdn(url, timeout=14, retries=3):
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=HDR)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(min(10, 2 * (attempt + 1)))
        except Exception:
            time.sleep(min(10, 2 * (attempt + 1)))
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--shard', type=int, required=True)
    ap.add_argument('--total', type=int, default=10)
    ap.add_argument('--mode', choices=['score_2026', 'plan_year', 'profile_cdn'], default='score_2026')
    ap.add_argument('--year', type=int, default=2026)
    ap.add_argument('--tasks', type=str, default='tasks_remaining.json')
    args = ap.parse_args()

    all_sids = json.loads(Path(args.tasks).read_text(encoding='utf-8'))
    my_sids = all_sids[args.shard :: args.total]
    out_path = Path(f'shard_{args.shard}.jsonl')
    err_path = Path(f'shard_{args.shard}_errors.txt')

    last_req_ts, rl_hits, req_n, rows_n, err_n, skip_cdn = 0.0, 0, 0, 0, 0, 0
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

    print(f'[START] mode={args.mode} year={args.year} shard={args.shard}/{args.total} sids={len(my_sids)}', flush=True)
    t0 = time.time()
    burned = False

    with out_path.open('w', encoding='utf-8') as fout, err_path.open('w', encoding='utf-8') as ferr:
        for idx, sid in enumerate(my_sids, 1):
            if burned and args.mode != 'profile_cdn':
                ferr.write(f'{sid}\tIP_BURNED_SKIPPED\n')
                err_n += 1
                continue
            try:
                sid_rows = 0
                if args.mode == 'profile_cdn':
                    info_d = fetch_cdn(f'https://static-data.gaokao.cn/www/2.0/school/{sid}/info.json')
                    pcs_d = fetch_cdn(f'https://static-data.gaokao.cn/www/2.0/school/{sid}/pc_special.json')
                    if info_d and isinstance(info_d.get('data'), dict):
                        di = info_d['data']
                        keep_info = {
                            k: di.get(k)
                            for k in [
                                'school_id', 'name', 'belong', 'department', 'province_name', 'city_name',
                                'f985', 'f211', 'dual_class_name', 'doublehigh', 'level_name', 'nature_name',
                                'school_nature_name', 'school_type_name', 'type_name', 'site', 'school_site',
                                'admissions', 'num_master', 'num_master2', 'master_arr', 'num_doctor',
                                'num_doctor2', 'doctor_arr', 'num_academician', 'num_subject', 'subject_arr',
                                'num_lab', 'num_library', 'gbh_num', 'recommend_master_rate',
                                'recommend_master_level', 'xueke_rank', 'dualclass', 'rank',
                                'ruanke_rank', 'xyh_rank', 'qs_world', 'us_rank', 'wsl_rank', 'qs_rank',
                                'eol_rank', 'code_enroll', 'zs_code', 'old_name',
                            ]
                            if k in di
                        }
                        rec = {'_sid': str(sid), 'info': keep_info}
                        if pcs_d and isinstance(pcs_d.get('data'), dict):
                            dp = pcs_d['data']
                            rec['pc_special'] = {
                                'nation_feature': dp.get('nation_feature') or [],
                                'educational_strength': dp.get('educational_strength') or {},
                                'special': dp.get('special') or [],
                                '1': dp.get('1') or [],
                            }
                        fout.write(json.dumps(rec, ensure_ascii=False, separators=(',', ':')) + '\n')
                        sid_rows = 1
                    else:
                        ferr.write(f'{sid}\tNO_INFO_JSON\n')
                        err_n += 1
                    req_n += 2
                    time.sleep(random.uniform(0.05, 0.15))

                elif args.mode == 'score_2026':
                    # Use static dic/specialscore.json first to skip schools with no 2026 data (zero API cost!)
                    dic = fetch_cdn(f'https://static-data.gaokao.cn/www/2.0/school/{sid}/dic/specialscore.json')
                    has_2026 = None
                    if dic and isinstance(dic.get('data'), dict):
                        yrs = dic['data'].get('newsdata', {}).get('year', {}).get('36')
                        if isinstance(yrs, list):
                            has_2026 = (2026 in [int(x) for x in yrs if str(x).isdigit()])
                    if has_2026 is False:
                        skip_cdn += 1
                    else:
                        page = 1
                        while True:
                            u = (
                                f'https://api.zjzw.cn/web/api/?local_batch_id=&local_province_id=36'
                                f'&local_type_id=&page={page}&school_id={sid}&size=20&special_group='
                                f'&uri=apidata/api/gk/score/special&year='
                            )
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
                                try:
                                    y = int(it.get('year') or 0)
                                except Exception:
                                    y = 0
                                if y > 0:
                                    min_yr = min(min_yr, y)
                                if y == 2026:
                                    it['_q_year'] = y
                                    it['_q_sid'] = str(sid)
                                    fout.write(json.dumps(it, ensure_ascii=False, separators=(',', ':')) + '\n')
                                    sid_rows += 1
                            nf = int(data.get('numFound') or 0)
                            if min_yr < 2026 or page * 20 >= nf or page >= 80:
                                break
                            page += 1
                        # Also grab 2026 score/province (single school, year=2026) if not skipped? Keep score/special fast first!

                elif args.mode == 'plan_year':
                    target_yr = int(args.year)
                    dic = fetch_cdn(f'https://static-data.gaokao.cn/www/2.0/school/{sid}/dic/specialplan.json')
                    has_yr = None
                    if dic and isinstance(dic.get('data'), dict):
                        yrs = dic['data'].get('newsdata', {}).get('year', {}).get('36')
                        if isinstance(yrs, list):
                            has_yr = (target_yr in [int(x) for x in yrs if str(x).isdigit()])
                    if has_yr is False:
                        skip_cdn += 1
                    else:
                        page = 1
                        while True:
                            u = (
                                f'https://api.zjzw.cn/web/api/?local_batch_id=&local_province_id=36'
                                f'&local_type_id=&page={page}&school_id={sid}&size=20&special_group='
                                f'&uri=apidata/api/gkv3/plan/school&year={target_yr}'
                            )
                            d = fetch_paced(u)
                            req_n += 1
                            data = d.get('data')
                            if not isinstance(data, dict):
                                break
                            items = data.get('item') or []
                            if not items:
                                break
                            for it in items:
                                it['_q_year'] = target_yr
                                it['_q_sid'] = str(sid)
                                fout.write(json.dumps(it, ensure_ascii=False, separators=(',', ':')) + '\n')
                                sid_rows += 1
                            nf = int(data.get('numFound') or 0)
                            if page * 20 >= nf or page >= 80:
                                break
                            page += 1

                fout.flush()
                rows_n += sid_rows
                if idx % 20 == 0 or idx == len(my_sids):
                    print(
                        f'  [PROG] mode={args.mode} shard={args.shard} {idx}/{len(my_sids)} '
                        f'rows={rows_n} req={req_n} skip_cdn={skip_cdn} rl={rl_hits} err={err_n} '
                        f'elapsed={(time.time()-t0)/60:.1f}m',
                        flush=True,
                    )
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

    print(
        f'[DONE] mode={args.mode} year={args.year} shard={args.shard} | sids={len(my_sids)} '
        f'| rows={rows_n} | req={req_n} | skip_cdn={skip_cdn} | rl={rl_hits} | err={err_n} | burned={burned}',
        flush=True,
    )


if __name__ == '__main__':
    main()
