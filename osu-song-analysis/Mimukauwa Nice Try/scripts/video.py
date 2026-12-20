#!/usr/bin/env python3
"""MV 视频分析：场景切换检测、等间隔/关键帧抽取、contact sheet 与节奏统计。

视频来自 Lude osz（video.mp4, 1280x720@24, 218.208 s, 5237 帧），时间轴与 osu 谱面一致。
产出：
  data/video_stats.json
  charts/video/key/*.jpg          关键时间点全分辨率帧（供直接读图分析）
  charts/video/frames/*.jpg       每 4 秒一帧（480x270）
  charts/video/contact_1..5.jpg   4×3 contact sheet
"""
import json, os, re, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA, CHARTS, VIDEO_MAIN, SECTIONS

OUT = DATA
VIDIR = os.path.join(CHARTS, 'video')
FRAMES = os.path.join(VIDIR, 'frames')
KEYS = os.path.join(VIDIR, 'key')
os.makedirs(FRAMES, exist_ok=True)
os.makedirs(KEYS, exist_ok=True)

KEY_TIMES = [2.5, 8.9, 12.0, 17.0, 18.1, 35.9, 41.3, 55.0, 69.8, 80.0, 86.0,
             90.0, 94.0, 100.0, 110.2, 146.5, 161.3, 168.8, 178.7, 184.5, 194.0,
             201.0, 205.0, 216.0]


def ffprobe_info():
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries',
                          'stream=codec_name,width,height,r_frame_rate,nb_frames,bit_rate:format=duration,bit_rate',
                          '-of', 'json', VIDEO_MAIN], capture_output=True, text=True).stdout
    return json.loads(out)


def detect_cuts():
    p = subprocess.run(['ffmpeg', '-hide_banner', '-i', VIDEO_MAIN,
                        '-vf', "select='gt(scene,0.2)',showinfo", '-an', '-f', 'null', '-'],
                       capture_output=True, text=True)
    cuts = [round(float(x), 3) for x in re.findall(r'pts_time:([0-9.]+)', p.stderr)]
    cuts = sorted(set(c for c in cuts if c >= 0))
    return cuts


def grab(t, dest, scale=None):
    cmd = ['ffmpeg', '-v', 'error', '-ss', str(t), '-i', VIDEO_MAIN, '-frames:v', '1', '-q:v', '3']
    if scale:
        cmd += ['-vf', f'scale={scale[0]}:{scale[1]}']
    cmd += [dest, '-y']
    subprocess.run(cmd, check=True)


def contact_sheets(times):
    tw, th, cols, rows = 480, 270, 4, 3
    per = cols * rows
    sheets = []
    for si in range((len(times) + per - 1) // per):
        sheet = Image.new('RGB', (cols * tw, rows * th), (18, 18, 18))
        d = ImageDraw.Draw(sheet)
        for j, t in enumerate(times[si * per:(si + 1) * per]):
            fn = os.path.join(FRAMES, f'frame_{t:05.1f}.jpg')
            if not os.path.exists(fn):
                grab(t, fn, (tw, th))
            im = Image.open(fn).resize((tw, th))
            x, y = (j % cols) * tw, (j // cols) * th
            sheet.paste(im, (x, y))
            d.rectangle([x, y, x + 58, y + 17], fill=(0, 0, 0))
            d.text((x + 4, y + 3), f'{t:.0f}s', fill=(255, 255, 0))
        out = os.path.join(VIDIR, f'contact_{si + 1}.jpg')
        sheet.save(out, quality=88)
        sheets.append(os.path.relpath(out, os.path.dirname(CHARTS)))
    return sheets


def main():
    cuts = detect_cuts()

    # 每 4 秒一帧 + contact sheet
    times = [float(t) for t in range(0, 217, 4)]
    sheets = contact_sheets(times)

    # 关键帧全分辨率
    for t in KEY_TIMES:
        grab(t, os.path.join(KEYS, f'key_{t:05.1f}s.jpg'))

    # 分段统计：场景切换密度 × 谱面密度 × 音频
    bm = json.load(open(os.path.join(DATA, 'beatmap_stats.json'), encoding='utf-8'))
    ac = json.load(open(os.path.join(DATA, 'acoustic.json'), encoding='utf-8'))
    ps = {r['t']: r for r in ac['per_second']}
    dens = {b['t']: b['nps'] for b in bm['density_2s']}

    sec_rows = []
    for name, a, b in SECTIONS:
        cc = [c for c in cuts if a <= c < b]
        rows = [ps[t] for t in ps if a <= t + 0.5 < b]
        dur = b - a
        sec_rows.append({
            'section': name, 'start': a, 'end': b,
            'cuts': len(cc), 'cuts_per_min': round(len(cc) / dur * 60, 1) if dur else 0,
            'cut_times': cc,
            'rms_db': round(float(np.mean([r['rms_db'] for r in rows])), 2) if rows else None,
            'centroid': round(float(np.mean([r['centroid'] for r in rows])), 1) if rows else None,
        })

    # 2 秒窗场景切换数与谱面 nps / RMS 的相关
    bins = []
    for s in range(0, 204, 2):
        cc = sum(1 for c in cuts if s <= c < s + 2)
        rms = [ps[t]['rms_db'] for t in range(s, min(s + 2, 220)) if t in ps]
        bins.append({'t': s, 'cuts': cc, 'nps': dens.get(s, 0.0),
                     'rms_db': round(float(np.mean(rms)), 2) if rms else None})
    arr_c = np.array([b['cuts'] for b in bins], dtype=float)
    arr_n = np.array([b['nps'] for b in bins], dtype=float)
    arr_r = np.array([b['rms_db'] if b['rms_db'] is not None else -60 for b in bins], dtype=float)
    corr = {
        'cuts_vs_nps': round(float(np.corrcoef(arr_c, arr_n)[0, 1]), 3),
        'cuts_vs_rms': round(float(np.corrcoef(arr_c, arr_r)[0, 1]), 3),
    }

    info = ffprobe_info()
    stats = {
        'video': os.path.basename(VIDEO_MAIN),
        'ffprobe': info,
        'scene_threshold': 0.2,
        'scene_cuts_s': cuts,
        'scene_cut_count': len(cuts),
        'key_frames': [f'charts/video/key/key_{t:05.1f}s.jpg' for t in KEY_TIMES],
        'contact_sheets': sheets,
        'fixed_frame_interval_s': 4,
        'sections': sec_rows,
        'bins_2s': bins,
        'corr': corr,
    }
    json.dump(stats, open(os.path.join(OUT, 'video_stats.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print('cuts', len(cuts), 'sheets', len(sheets), 'corr', corr)
    for r in sec_rows:
        print(f"{r['section']:<34} cuts={r['cuts']:>2} ({r['cuts_per_min']:>4.1f}/min) "
              f"rms={r['rms_db']:>6.1f} cent={r['centroid']:>5.0f}")


if __name__ == '__main__':
    main()
