# Battle镜头参考库


## 阅读方式
这是原文参考层，不能把 Mixed 编号直接提交其他工具。先按本节点实际顺序映射用途，再绑定当前项目附件。节点序号不是最终剪辑顺序。

## 实际资产
6 个图片节点：双方各 1 张四宫格、1 张场景、1 张手持麦克风、2 张宣传海报。6 个音频节点，10 个视频节点。视频输入未引用海报；没有独立观众参考图、对手反应参考图或逐镜演唱起始图。场景与麦克风为上传资源，无生图 prompt；不得伪造“原作者场景生图提示词”。

## 视频引用矩阵
|节点|用途|实际 Mixed 顺序|时长设置|
|---|---|---|---|
|1|项羽主唱第一段|1=古人开麦_人物形象设计_系列07_项羽(image)；2=麦克风(image)；3=项羽 1(audio)；4=古人开麦_人物形象设计_系列08_刘邦(image)；5=场景(image)|30秒|
|2|项羽主唱第二段|1=古人开麦_人物形象设计_系列07_项羽(image)；2=古人开麦_人物形象设计_系列08_刘邦(image)；3=场景(image)；4=项羽 2(audio)；5=麦克风(image)|30秒|
|3|刘邦主唱第一段|1=古人开麦_人物形象设计_系列08_刘邦(image)；2=麦克风(image)；3=古人开麦_人物形象设计_系列07_项羽(image)；4=刘邦 1(audio)；5=场景(image)|30秒|
|4|刘邦主唱第二段（缺音频）|1=古人开麦_人物形象设计_系列08_刘邦(image)；2=古人开麦_人物形象设计_系列07_项羽(image)；3=麦克风(image)；4=场景(image)|30秒|
|5|DJ特写|1=场景(image)|8秒|
|6|观众后方大景|1=场景(image)；2=古人开麦_人物形象设计_系列07_项羽(image)；3=古人开麦_人物形象设计_系列08_刘邦(image)|10秒|
|7|双人谢幕拉远|1=场景(image)；2=古人开麦_人物形象设计_系列07_项羽(image)；3=古人开麦_人物形象设计_系列08_刘邦(image)|10秒|
|8|观众面部特写与喊声|1=场景(image)|15秒|
|9|刘邦补句快速推拉|1=古人开麦_人物形象设计_系列07_项羽(image)；2=古人开麦_人物形象设计_系列08_刘邦(image)；3=场景(image)；4=刘邦补 1(audio)|6秒|
|10|刘邦补句中景跟拍|1=古人开麦_人物形象设计_系列07_项羽(image)；2=古人开麦_人物形象设计_系列08_刘邦(image)；3=场景(image)；4=刘邦补 4(audio)|6秒|

## 已发现原工程问题（保留原文、适配时修正）
- 节点4：实际 mixedList/audioList 没有音频；audioListOrder 的残留不能算已绑定。正文音乐/flow 引用为空。必须绑定新音频并填歌词，不可照搬残缺版。
- 节点3：开头映射项羽=Mixed3，但后文又称对手为刘邦；节点2也有指向刘邦图却写项羽的冲突。用 ID 与实际参考图判断身份，不能盲目全局替换名字。
- 节点1：顶层 duration=5，settings.duration=30；记录冲突，原工程设置不代表 Muse 能力。
- 节点9/10：文本要求手持麦克风，但没有单独麦克风引用；需要稳定道具时明确新增道具槽位，并注明属于项目补强。
- 场景图含麦架而主唱提示词写手持麦；选定项目方案消歧，不能同时写扶杆和手持移动。
- 节点8确实有观众脸部特写和“楚霸王／yeah／找借口”喊声。新项目必须重写口号与触发位置；原歌项目不能擅自叠加新声轨。
- 节点7是双方谢幕，不是独立对手反应。对手反应在主唱1—4的扫镜中；若另做反打，应标“项目增补”，不冒称原节点。

## B01｜项羽主唱第一段
原模式：mixed2video；原模型：star-video2.5；原设置：{"ratio": "16:9", "resolution": "720p", "duration": 30, "enableSound": "on"}

实际绑定：
- Mixed 1：古人开麦_人物形象设计_系列07_项羽；image
- Mixed 2：麦克风；image
- Mixed 3：项羽 1；audio
- Mixed 4：古人开麦_人物形象设计_系列08_刘邦；image
- Mixed 5：场景；image

```text
参考：项羽 {{Mixed 1}} 、刘邦 {{Mixed 4}} 、现场 {{Mixed 5}} 、音乐 {{Mixed 3}} 。项羽和刘邦，freestyle rap battle 对战的双方，站在 {{Mixed 5}} 舞台中央，斗狠的状态，项羽对刘邦说唱。
【核心 · 必须严格执行】 在一场地下 rap battle 中， {{Mixed 1}} 手持麦克风 {{Mixed 2}} ，严格按照 {{Mixed 3}} 的音乐内容进行说唱（歌词：我是西楚霸王 力能举顶 一个人 压全场
破斧沉舟 巨鹿一战 把秦军主力 全打光
楚国名门之后 天生双同 上阵横冲直撞
你四十好几 四水亭常 混吃混喝 一身痞子样
鸿门宴上 请你喝酒 你吓得点头哈腰忙
我放你一马 你回头就反咬 活脱脱一副白眼狼
约你单挑 你说情愿斗智 不斗力 躲得比谁都慌
我抓你爹要下锅 你说 煮好了 分我一碗汤
连亲爹都不要 你心比锅底还凉
打败仗 你把亲生儿女踹下车 跑得比谁都慌
你自己不会打仗 全靠韩信肖何张良
我烧了秦王宫 图个）——口型、咬字、节奏、flow 与 {{Mixed 3}} 精确同步，像真的在跟着这段音乐现场表演，嘴部始终清晰可见。他全程嚣张、得意、英武、霸气，身体随节奏有力晃动，偶尔用手指向对面的对手 {{Mixed 4}} 刘邦，偶尔对着全场观众，在说唱的同时用大幅手势去带动观众的情绪。
【氛围】 古代酒馆里的地下说唱现场，古今对撞：背景现代 DJ 台灯光闪烁，人群围拢四周、高举拳头欢呼起哄，烟雾在追光里飘散。
【摄影】 手持跟拍，一镜到底，强烈的手持呼吸感，镜头轻微自然地晃动，贴近 {{Mixed 1}} 项羽，以中近景和近景为主，偶尔扫到对面的对手 的反应和人群氛围，始终以正在说唱的项羽为中心。
【光影质感】 硬光从头顶打在项羽身上、四周压暗，高对比，16mm 颗粒，自然肤色，真实粗粝，运动连贯，无畸变。无字幕、无水印、无画面文字。
```

## B02｜项羽主唱第二段
原模式：mixed2video；原模型：star-video2.5；原设置：{"ratio": "16:9", "resolution": "720p", "duration": 30, "enableSound": "on", "enablePortraitCheck": 1}

实际绑定：
- Mixed 1：古人开麦_人物形象设计_系列07_项羽；image
- Mixed 2：古人开麦_人物形象设计_系列08_刘邦；image
- Mixed 3：场景；image
- Mixed 4：项羽 2；audio
- Mixed 5：麦克风；image

```text
参考：项羽 {{Mixed 1}} 、刘邦 {{Mixed 2}} 、现场 {{Mixed 3}} 、音乐 {{Mixed 4}} 。项羽和刘邦，freestyle rap battle 对战的双方，站在 {{Mixed 3}} 舞台中央，斗狠的状态，项羽对刘邦说唱。
【核心 · 必须严格执行】 在一场地下 rap battle 中， {{Mixed 1}} 手持麦克风 {{Mixed 5}} ，严格按照 {{Mixed 4}} 的音乐内容进行说唱（歌词：一身痞子样
鸿门宴上 请你喝酒 你吓得点头哈腰忙
我放你一马 你回头就反咬 活脱脱一副白眼狼
约你单挑 你说情愿斗智 不斗力 躲得比谁都慌
我抓你爹要下锅 你说 煮好了 分我一碗汤
连亲爹都不要 你心比锅底还凉
打败仗 你把亲生儿女踹下车 跑得比谁都慌
你自己不会打仗 全靠韩信肖何张良
我烧了秦王宫 图个痛快 你约法三章 全靠装
乌江我不渡 这脸面我自己扛
千年后 提起英雄 第一个想到我楚霸王）——口型、咬字、节奏、flow 与 {{Mixed 4}} 精确同步，像真的在跟着这段音乐现场表演，嘴部始终清晰可见。他全程嚣张、得意、英武、霸气，身体随节奏有力晃动，偶尔用手指向对面的对手 {{Mixed 2}} 刘邦，偶尔对着全场观众，在说唱的同时用大幅手势去带动观众的情绪。
【氛围】 古代酒馆里的地下说唱现场，古今对撞：背景现代 DJ 台灯光闪烁，人群围拢四周、高举拳头欢呼起哄，烟雾在追光里飘散。
【摄影】 手持跟拍，一镜到底，强烈的手持呼吸感，镜头轻微自然地晃动，贴近 {{Mixed 1}} 项羽，以中近景和近景为主，偶尔扫到对面的对手 的反应和人群氛围，始终以正在说唱的项羽为中心。
【光影质感】 硬光从头顶打在项羽身上、四周压暗，高对比，16mm 颗粒，自然肤色，真实粗粝，运动连贯，无畸变。无字幕、无水印、无画面文字。
```

## B03｜刘邦主唱第一段
原模式：mixed2video；原模型：star-video2.5；原设置：{"ratio": "16:9", "resolution": "720p", "duration": 30, "enableSound": "on"}

实际绑定：
- Mixed 1：古人开麦_人物形象设计_系列08_刘邦；image
- Mixed 2：麦克风；image
- Mixed 3：古人开麦_人物形象设计_系列07_项羽；image
- Mixed 4：刘邦 1；audio
- Mixed 5：场景；image

```text
参考：项羽 {{Mixed 3}} 、刘邦 {{Mixed 1}} 、现场 {{Mixed 5}} 、音乐 {{Mixed 4}} 。项羽和刘邦，freestyle rap battle 对战的双方，站在 {{Mixed 5}} 舞台中央，斗狠的状态，刘邦对着项羽说唱。
【核心 · 必须严格执行】 在一场地下 rap battle 中， {{Mixed 1}} 手持麦克风 {{Mixed 2}} ，严格按照 {{Mixed 4}} 的音乐内容进行说唱（歌词：我承认 单挑我不敢 跟你硬凑
可你也就一身蛮力 白瞎了这副好身手
红门宴 给你机会你不中用
范增数到三 你却没动手
你偏妇人之仁 放我走 当断不断 早晚栽跟头
你范增 都给气走 最后身边 还剩谁留
我不如张良 不如萧何 不如韩信
可这三个人才 都替我卖命
你说 谁更有一手 再牛 也都被我收
你赢了七十多仗 一场就把老本全弄丢
我输了又输 最后四面楚歌 送你走
你说）——口型、咬字、节奏、flow 与 {{Mixed 4}} 精确同步，像真的在跟着这段音乐现场表演，嘴部始终清晰可见。他全程嚣张、得意、英武、霸气，身体随节奏有力晃动，偶尔用手指向对面的对手 {{Mixed 3}} 刘邦，偶尔对着全场观众，在说唱的同时用大幅手势去带动观众的情绪。
【氛围】 古代酒馆里的地下说唱现场，古今对撞：背景现代 DJ 台灯光闪烁，人群围拢四周、高举拳头欢呼起哄，烟雾在追光里飘散。
【摄影】 手持跟拍，一镜到底，强烈的手持呼吸感，镜头轻微自然地晃动，贴近 {{Mixed 1}} 刘邦 ，以中近景和近景为主，偶尔扫到对面的对手 的反应和人群氛围，始终以正在说唱的刘邦为中心。
【光影质感】 硬光从头顶打在项羽身上、四周压暗，高对比，16mm 颗粒，自然肤色，真实粗粝，运动连贯，无畸变。无字幕、无水印、无画面文字。
```

## B04｜刘邦主唱第二段（缺音频）
原模式：mixed2video；原模型：star-video2.5；原设置：{"ratio": "16:9", "resolution": "720p", "duration": 30, "enableSound": "on"}

实际绑定：
- Mixed 1：古人开麦_人物形象设计_系列08_刘邦；image
- Mixed 2：古人开麦_人物形象设计_系列07_项羽；image
- Mixed 3：麦克风；image
- Mixed 4：场景；image

```text
参考：项羽 {{Mixed 2}} 、刘邦 {{Mixed 1}} 、现场 {{Mixed 4}} 、音乐 。项羽和刘邦，freestyle rap battle 对战的双方，站在 {{Mixed 4}} 舞台中央对视，斗狠的状态，刘邦对着项羽说唱。
【核心 · 必须严格执行】 在一场地下 rap battle 中， {{Mixed 1}} 手持麦克风 {{Mixed 3}} ，严格按照 的音乐内容进行说唱——口型、咬字、节奏、flow 与 精确同步，像真的在跟着这段音乐现场表演，嘴部始终清晰可见。他全程嚣张、得意、英武、霸气，身体随节奏有力晃动，偶尔用手指向对面的对手 {{Mixed 2}} 项羽，偶尔对着全场观众，在说唱的同时用大幅手势去带动观众的情绪和全场律动。
【氛围】 古代酒馆里的地下说唱现场，古今对撞：背景现代 DJ 台灯光闪烁，人群围拢四周、高举拳头欢呼起哄，烟雾在追光里飘散。
【摄影】 手持跟拍，一镜到底，强烈的手持呼吸感，镜头轻微自然地晃动，贴近 {{Mixed 1}} 刘邦 ，以中近景和近景为主，偶尔扫到对面的对手 {{Mixed 2}} 的反应和人群氛围，始终以正在说唱的刘邦为中心。
【光影质感】 硬光从头顶打在刘邦身上、四周压暗，高对比，16mm 颗粒，自然肤色，真实粗粝，运动连贯，无畸变。无字幕、无水印、无画面文字。
```

## B05｜DJ特写
原模式：mixed2video；原模型：star-video2.5；原设置：{"ratio": "16:9", "resolution": "720p", "duration": 8, "enableSound": "on"}

实际绑定：
- Mixed 1：场景；image

```text
照片级写实手持近景，夜晚 {{Mixed 1}} 一座中国古代酒馆内，一个身着秦汉文士长袍、古装打扮的DJ站在一个完全现场现代化的专业DJ台前，LED灯闪烁，两台黑胶唱机和一台混音台。DJ双手操作黑胶唱片，搓碟、推动推子，身体跟着节拍晃动，神情专注、投入，一只耳朵戴着耳机。侧光打在设备和他的脸上，背景里人群和舞台灯光虚化，烟雾飘动。强烈的手持呼吸感，粗粝的16mm胶片颗粒，皮肤质感真实，真实电影质感，无字幕、无水印、无品牌文字。
```

## B06｜观众后方大景
原模式：mixed2video；原模型：star-video2.5；原设置：{"ratio": "16:9", "resolution": "720p", "duration": 10, "enableSound": "on", "enablePortraitCheck": 1}

实际绑定：
- Mixed 1：场景；image
- Mixed 2：古人开麦_人物形象设计_系列07_项羽；image
- Mixed 3：古人开麦_人物形象设计_系列08_刘邦；image

```text
照片级写实，远景，场景 {{Mixed 1}} ，摄影机从密密麻麻、身着秦汉古装的人群后方手持拍摄，他们挤在古代酒馆的说唱对战台前， {{Mixed 2}} 和 {{Mixed 3}} 在舞台中央面对面进行 rap battle,所有观众全都跟着节拍用力点头，举起拳头、挥动手做嘻哈手势，张嘴欢呼，有人端着酒杯大笑，手举在空中。强烈的舞台灯光扫过他们的后脑勺和举起的手，灰尘和烟雾在光束中，前方两个正在说唱对战的身影和一个现代DJ台。强烈的手持呼吸感和拥挤晃动，粗粝的16mm胶片颗粒，真实电影质感，无字幕、无水印、无画面文字。
```

## B07｜双人谢幕拉远
原模式：mixed2video；原模型：star-video2.5；原设置：{"ratio": "16:9", "resolution": "720p", "duration": 10, "enableSound": "on"}

实际绑定：
- Mixed 1：场景；image
- Mixed 2：古人开麦_人物形象设计_系列07_项羽；image
- Mixed 3：古人开麦_人物形象设计_系列08_刘邦；image

```text
照片级写实，一镜到底，夜晚一座中国古代酒馆内 {{Mixed 1}} ，rap battle对战结束后， {{Mixed 2}} {{Mixed 3}} 两位说唱者各自带着微笑，用不同的嘻哈手势朝不同方向的观众致意：项羽举起拳头捶了捶胸口，刘邦张开双臂向观众挥手。古装观众爆发出欢呼、起哄、鼓掌，举起手像在投票，气氛达到顶点。摄影机从舞台中央的大景开始，缓缓向后、向上拉远，不断后撤，最后定格在整个挤满人群的酒馆大圈的大远景，舞台灯和灯笼在发光。强烈的手持感逐渐过渡到稳定的拉远，粗粝的16mm胶片颗粒，皮肤质感真实，烟雾弥漫，高对比，真实电影质感，无字幕、无水印、无画面文字。
```

## B08｜观众面部特写与喊声
原模式：mixed2video；原模型：star-video2.5；原设置：{"ratio": "16:9", "resolution": "720p", "duration": 15, "enableSound": "on"}

实际绑定：
- Mixed 1：场景；image

```text
照片级写实，在古代酒馆 {{Mixed 1}} 的舞台上拍台下古装观众，捕捉人群中的几张脸：一个人专注地跟着节拍点头，另一个人大笑，第三个人朝着舞台鼓掌，还有人兴奋地拍朋友的肩膀、用手指点。舞台灯光在他们脸上扫过，从暖金色转到阴影，烟雾飘动。强烈的手持呼吸感，一群观众兴奋的一起喊：“楚霸王！”，之后，另一群观众一边挥拳一边喊：“yeah！”，再之后，另一群观众兴奋的喊：“找借口”，粗粝的16mm胶片颗粒，皮肤质感可见毛孔，真实电影质感，无字幕、无水印、无画面文字。
```

## B09｜刘邦补句快速推拉
原模式：mixed2video；原模型：star-video2.5；原设置：{"ratio": "16:9", "resolution": "720p", "duration": 6, "enableSound": "on"}

实际绑定：
- Mixed 1：古人开麦_人物形象设计_系列07_项羽；image
- Mixed 2：古人开麦_人物形象设计_系列08_刘邦；image
- Mixed 3：场景；image
- Mixed 4：刘邦补 1；audio

```text
参考： {{Mixed 1}} 项羽 、 {{Mixed 2}} 刘邦 、 {{Mixed 3}} 现场 、 {{Mixed 4}} 音乐 。项羽和刘邦，freestyle rap battle 对战的双方，站在 舞台中央对视，斗狠的状态，刘邦说唱。
【核心 · 必须严格执行】 在一场地下 rap battle 中， {{Mixed 2}} 手持麦克风 ，严格按照 {{Mixed 4}} 的音乐内容进行说唱(歌词：红门宴 给你机会你不中用
范增数到三 你却没动手)——口型、咬字、节奏、flow 与 精确同步，像真的在跟着这段音乐现场表演，嘴部始终清晰可见。他全程嚣张、得意、英武、霸气，身体随节奏有力晃动，刘邦一开始激动的指着项羽，然后在说唱的同时转向观众，用大幅手势和身体幅度去带动观众全场律动。
【氛围】 古代酒馆里的地下说唱现场，古今对撞：背景现代 DJ 台灯光闪烁，人群围拢四周、高举拳头欢呼起哄，烟雾在追光里飘散。
【摄影】 在 {{Mixed 2}} 面前手持晃动感跟拍，急速推拉。
【光影质感】 硬光从头顶打在刘邦身上、四周压暗，高对比，16mm 颗粒，自然肤色，真实粗粝，运动连贯，无畸变。无字幕、无水印、无画面文字。
```

## B10｜刘邦补句中景跟拍
原模式：mixed2video；原模型：star-video2.5；原设置：{"ratio": "16:9", "resolution": "720p", "duration": 6, "enableSound": "on", "enablePortraitCheck": 1}

实际绑定：
- Mixed 1：古人开麦_人物形象设计_系列07_项羽；image
- Mixed 2：古人开麦_人物形象设计_系列08_刘邦；image
- Mixed 3：场景；image
- Mixed 4：刘邦补 4；audio

```text
参考： 项羽 {{Mixed 1}} 、 刘邦 {{Mixed 2}} 、 现场 {{Mixed 3}} 、 音乐 {{Mixed 4}} 。项羽和刘邦，freestyle rap battle 对战的双方，站在 {{Mixed 3}} 舞台中央对视，斗狠的状态，刘邦对着项羽说唱。
【核心 · 必须严格执行】 在一场地下 rap battle 中， 手持麦克风 ，严格按照 {{Mixed 4}} 的音乐内容进行说唱(歌词：我不如张良 不如萧何 不如韩信
可这三个人才 都替我卖命！)——口型、咬字、节奏、flow 与 精确同步，像真的在跟着这段音乐现场表演，嘴部始终清晰可见。他全程嚣张、得意、英武、霸气，身体随节奏有力晃动，刘邦一开始激动的指着项羽，然后马上转向观众在说唱的同时用大幅手势和身体幅度去带动观众律动，全场欢呼。
【氛围】 古代酒馆里的地下说唱现场，古今对撞：背景现代 DJ 台灯光闪烁，人群围拢四周、高举拳头欢呼起哄，烟雾在追光里飘散。
【摄影】 手持晃动呼吸感跟拍对着 {{Mixed 2}} ，以中景和大景为主。
【光影质感】 硬光从头顶打在刘邦身上、四周压暗，高对比，16mm 颗粒，自然肤色，真实粗粝，运动连贯，无畸变。无字幕、无水印、无画面文字。
```

## 四宫格生图原文（仅角色节点）

### 古人开麦_人物形象设计_系列07_项羽
```text
Ultra-photorealistic character reference sheet of a young Chinese warrior-king, arranged as a clean 2x2 grid, four views in one image, neutral flat warm-gray studio background, photorealistic cinematic photography, natural skin texture with pores, even soft studio lighting, full-frame camera, 50mm lens, 8k, no text, no watermark.
Top-left (panel 1/4): front-facing head-and-shoulders portrait close-up of a young Chinese man around 28, tall and powerfully built; strong, handsome, heroic face with a square jaw, thick bold eyebrows, fierce determined eyes, very subtle double-pupil (natural, not exaggerated), clean-shaven or very light stubble; commanding, proud, aggressive expression.
Panels 2-4: full-body turnaround of the SAME character shown HEADLESS (neck cleanly cropped at the collar), presenting front, side-profile, and back views; wearing elaborate Chu-style warrior armor in black and bronze, lacquered leather and metal plates, large shoulder guards, bracers, a dark cape, layered skirt-like armor flaps, tall leather boots; strong upright heroic stance; consistent armor, proportions and details across all three.
All four panels consistent, same person, period-accurate Chu armor, documentary realism, realistic metal and leather, natural folds.
```

### 古人开麦_人物形象设计_系列08_刘邦
```text
Ultra-photorealistic character reference sheet of a Chinese Han-dynasty founder, arranged as a clean 2x2 grid, four views in one image, neutral flat warm-gray studio background, photorealistic cinematic photography, natural skin texture with pores, even soft studio lighting, full-frame camera, 50mm lens, 8k, no text, no watermark.
Top-left (panel 1/4): front-facing head-and-shoulders portrait close-up of a middle-aged Chinese man around 48; long prominent high nose bridge, broad "dragon" forehead, long handsome full beard and mustache, weathered shrewd face with crow’s feet, slightly tanned skin, a street-smart confident half-smile, relaxed and witty eyes.
Panels 2-4: full-body turnaround of the SAME character shown HEADLESS (neck cleanly cropped at the collar), presenting front, side-profile, and back views; wearing a Han-dynasty commoner-turned-noble loose cross-collar robe in dark earthy red, brown and black, cloth sash, simple fabric layers, plain cloth shoes; relaxed easy stance; consistent robe, fabric folds and proportions across all three.
All four panels consistent, same person, period-accurate Han clothing, documentary realism, realistic fabric, natural wrinkles.
```
