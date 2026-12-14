#!/usr/bin/env bash
# 检查 explainer-video v2 运行依赖（核心必装 4 项 + 可选 5 项），缺核心依赖退出码 1
python3 -c "import importlib.util as u,sys; m=[('av',1),('cv2',1),('numpy',1),('PIL',1),('edge_tts',0),('pypinyin',0),('faster_whisper',0),('pymupdf',0),('pyJianYingDraft',0)]; [print(('ok   ' if u.find_spec(x) else ('MISSING ' if c else 'note  '))+('python:' if c else 'optional:')+x) for x,c in m]; sys.exit(0 if all(u.find_spec(x) for x,c in m if c) else 1)"
