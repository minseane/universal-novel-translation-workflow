# Target Language Style Guide — Vietnamese (`vi`)

> Use the book's editorial choices, consistent Vietnamese spelling and Unicode CLDR conventions.
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `NEW` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Variant, Orthography & Register Calibration (`vi-VN`)

When choices conflict, preserve these in order.
1. Meaning, including roles, negation, conditions, values and units.
2. Every narrative beat and intended ambiguity. Leave subtext implicit.
3. Character voice and locked terms. Check the longest match, CAST_RELATIONS and NEGATIVE_KEEP in context.
4. Natural Vietnamese and the rhythm of the scene.

- **`[STYLE_OPTION]` Neutral Standard Vietnamese:** Default to standard literary Vietnamese accessible nationwide; lock regional flavoring (Northern vs Southern colloquial particles like `nhé/nhỉ/ạ` vs `nha/nè/hen`) ONLY when characterizing regional dialects or explicitly requested at `NEW`.
- **Tone-Mark & Spelling Consistency (`[DEFAULT]`):** Lock modern vs classical spelling conventions once (`i/y` in `kỹ/kĩ`, `lý/lí`, `tỷ/tỉ`, `kỳ/kì`; NFC Unicode normalization mandatory so diacritics never break search or radar!).
- **Read the whole sentence.** What will a Vietnamese reader grasp at once? Check book locks, established community names and deliberate parody first. If a literal reading hides the joke, misleads by sound or gives a stiff calque, recast the phrase. Keep clear, resonant Sino-Vietnamese for titles, realms, ranks, established terms, shared roots, idioms or puns. Prefer everyday Vietnamese for ordinary actions and objects, even alongside formal titles. Avoid both casual downgrades of dignified titles and unmotivated archaisms in modern dialogue. Keep source brackets and approved notes. Never insert editorial glosses. Flag a conflicting lock for Main.

---

## 2. Dialogue Typography & Punctuation

- **`[STYLE_OPTION]` Dialogue Quote Style (lock once at `NEW`):**
  - Default webnovel/digital fiction: `"..."` or `“...”` (nested `'...'` / `‘...’`), one speaker per paragraph.
  - Traditional print/literary alternative: `— ` (em-dash dialogue opener) or `«...»` (French-influenced Vietnamese classics).
- **`[HARD]` Function-First Punctuation, Titles & Multi-Paragraph Dialogue:** Before normalizing quotes, brackets, or dividers, ask who can read the line, who replies, and whether the scene continues (alerts locate checks, not permission to delete). Normalize only genuine spoken dialogue per the novel's lock; for multi-paragraph speech by the same speaker, open the quote at each paragraph and close only on the final paragraph. Format chapter titles in natural Vietnamese Sentence Case (`Chương N:`, capitalizing sentence start, post-`!`/`?`, and proper names) per book lock rather than rigid Title Case; keep standard initial periods in Western names. Convert `……` -> `...` (keeping standalone scene breaks distinct), `1、` -> `1. `, strip fullwidth CJK spaces (`　`), and remove stray spaces before `! ? , . : ;` and inside brackets. Rewrite asides with one or two long dashes and AI SFX dashes (`"Leng keng — tiếng chuông..."` -> natural prose). Keep a single `—` only for a real break/interruption in the source or when the book locks `— ` dialogue openers. Prefer flowing prose or `, : ; . ... (...)`.
- Choose interjections by speaker and mood. Keep deliberate echoes and catchphrases, and revise mechanical repetition.
- **Plain TXT:** Separate speech from inner voice (`‘...’` or unquoted thought per book). Keep a character's private judgments distinct from narrator facts even in free indirect discourse. Convey emphasis through focus and word order (`chính anh`, `đâu phải anh`). Do not leave Markdown emphasis in prose. Preserve literal symbols and intentional scene dividers. Use plain titles with correct capitals.
- **UI & Non-Prose Channels:** Read function before styling — do not force non-system `【...】` (notebooks, inscriptions, forum titles, ironic emphasis, author notes) into game UI; keep genuine system boxes (`[...]` / `【...】` per profile), text messages, and forum threads cleanly separated from narration, and never let an afterword divider auto-strip following story content. Follow the book policy. Only for source or approved material, use `Lời tác giả:` for author messages and `Chú thích:` for explanatory notes. Never add translator notes.

---

## 3. Directed Pair-Wise Pronoun Matrix (`CAST_RELATIONS.json` — `[HARD]` Core Vietnamese Craft!)

Vietnamese has one of the richest **asymmetric social pronoun systems** in the world (`A -> B` ≠ `B -> A`). Pronouns carry age, kinship, hierarchy, intimacy, gender, irony, and hostility all at once:
- **`[HARD]` Lock Directed Pairs + Shift Triggers in `CAST_RELATIONS.json`:** Choose self-reference and address independently in each direction. Record exact `Speaker -> Addressee` pairs and `Chapter Range` transitions (`tôi – anh` -> `em – anh` after confession; `tại hạ – đạo hữu` -> `ta – ngươi` on betrayal; `tôi – cậu` -> `tao – mày` in rage).
- **Third-Person Distance, Honorifics & Age Neutrality:** Distinguish warm (`anh/cô/cậu/em/ông/bà`), classical/neutral (`hắn/nàng/y/chàng`), rough (`gã/ả/lão`), objects or a child spoken of affectionately (`nó`), and revered (`Ngài` per book lock vs lowercase `ngài` for ordinary officials; avoid two adjacent capitalized `Ngài`s for different entities). Compare narration against direct address and status milestones: rank alone never establishes divinity, later titles never pull backward, and ironic/locked choices stand. Prefer `Hoàng đế/Nữ đế + <Name>` in narration (`Bệ hạ` for direct speech). Do not map age-neutral honorifics (`先生/女士/Mr./Ms./〜さん/〜씨`) to `ông/bà/quý bà` for young or unconfirmed characters, yet keep role titles like `ông chủ` even for young owners. Separate narration, self-reference and address: *“Cậu đặt bút xuống. ‘Thưa ngài, tôi xin phép.’”* When adjacent pronouns collide, name one explicitly without breaking hidden identity.
- **Kinship Precision (`[HARD]`):** Distinguish paternal vs maternal elders (`bác` older uncle/aunt, `chú` father's younger brother, `cô` father's sister, `cậu` mother's brother, `dì` mother's sister) — never collapse all older men into `chú`!
- Check rank and direction in `ban tặng` vs `dâng lên`. Follow established address order (e.g., classical Sino-Vietnamese `name/title + đại nhân` where fitting, never default to `Đại nhân + name` in a modern Western setting). Avoid doubled titles or classifiers such as `anh Minh ca`, `Ngài Đấng` or `Núi X Sơn`.
- **Withheld identity:** Genre tags cannot establish gender, age or romance. If the actor stays clear, omit the pronoun. Otherwise use a confirmed name or role. Recast around the viewpoint when needed (“Đầu dây bên kia im bặt”). Preserve kinship when it matters to the plot. Avoid guessing a profession from a title or seniority from a sibling label. If a consequential choice remains uncertain, use the least speculative wording and tell Main for the W3 → W4 handoff.

---

## 4. Proper Nouns, Numerals & Units

- **Names:** Keep the spelling established for the person and edition. Verify identity before restoring a Western name. Apply Hán–Việt only with evidence and the book's naming policy. See §6 for source conventions.
- **[HARD] Numeric magnitudes:** Preserve the full value, unit and uncertainty. `1万/1만 = 10.000`, `1亿/1億/1억 = 100 triệu`, `10亿/10억 = 1 tỷ`. Keep “một vạn”, “ba vạn” or “mười vạn” when natural. Prefer “30 nghìn”, “1 triệu”, “10 triệu”, “100 triệu” or “1 tỷ” when a reader would have to calculate. Keep approximations such as “vài vạn”. Confirm that a number actually denotes a quantity before converting.

---

## 5. Vietnamese AI-TL Failure Catalog (`* -> vi`) — Anti-Convert & Anti-Calque
Thử cả câu và câu kế như người không biết nguyên tác. Xét ai nói với ai, mức thân và giọng cảnh. Giữ biệt danh, tên nhại có dụng ý và tên độc giả Việt dùng ổn định cho đúng bản. Đừng chêm lời giải thích giữa truyện.


1. **Convert-ese Syntax & Padding:** Stacked modifiers before nouns, overused `bị/được` passive calques (`được anh ấy nhìn thấy` instead of `anh ấy nhìn thấy`), `một cách + adj` (`một cách lạnh lùng` -> `lạnh lùng`), `tiến hành + verb` (`tiến hành tấn công` -> `tấn công`), `lập tức liền`, `vô ngữ`, `củ kết`, `đối với ... mà nói`.
2. **Tone and register:** Match the relationship. Avoid default “tôi – bạn” for lovers or enemies. Render a startled cry naturally (“Trời ơi!”) unless the scene really invokes a deity. Avoid calques like “Ôi Chúa ơi của tôi”. Keep familiar Vietnamese or Sino-Vietnamese slang when readers can catch the point. If a literal rendering hides it, choose words this speaker would use. Read the reply. Preserve tact, veiled mockery or sincere praise as the scene warrants. Keep a deadpan punchline in place. Keep both readings when the next line plays on them. Let a character miss the joke if the scene depends on it. Never add a fashionable meme to a sincere line.
3. **Check agency:** “Cánh cửa đang mở” describes a state. “Ai đó đã mở cửa” invents an actor and an event unless the scene shows them. “Chỉ mình tôi nghe thấy” and “Tôi chỉ nghe thấy tiếng gió” restrict different things.
- **Counter-Example (`[EXCEPTION]`):** Do NOT auto-delete `hắn`, `nàng`, `liền`, `bất quá` with a global banned-word filter — in classical xianxia/wuxia narration they are idiomatic! Likewise, keep deliberate `bị` when expressing genuine suffering/adversative passive (`bị mưa ướt sũng`, `bị phản bội`).
- **Ambiguous Case:** Sentence-initial pronoun capitalization after opening dialogue quotes (`“Hắn đi rồi.”`) vs lowercase mid-sentence (`anh nói: “...”, rồi quay đi`) — never let a mechanical regex lowercase proper names or uppercase narrative tags (`— anh khẽ nói.`).

---

## 6. Source-Specific Pitfalls (`Source × vi × Genre`)

Read this guide and the resolved source guide in full. Apply only the subsection matching the source language, including regional variants. If none matches, use the shared rules. Preserve explicit book locks.

### 6.1 From Chinese (zh -> vi)
- 两头巨怪 đuổi theo là **hai con quái vật**, không phải “hai đầu quái vật”. 双头 mới gợi một thân hai đầu. 张三等四人 là bốn người **tính cả** người vừa nêu. 差点 là suýt, không phải phỏng đoán. Với 差点没, xem kết cuộc và điều người nói mong tránh. 亿点点 đùa về mức độ, khác 三亿 là 300 triệu.
- Trêu ai 中二 thì “làm màu kiểu tuổi mới lớn” rõ hơn “trung nhị”. Giữ lối nhại có chủ ý. 贤者时间 không nhất thiết là “thời gian hiền giả”. Sau cơn hưng phấn có thể là “phút tỉnh táo”, sau ân ái đừng xóa hàm ý, còn 贤者 thật là chức danh. 社死 nói quá là “xấu hổ muốn độn thổ”, khác mất danh dự thật. 闷骚 ngoài kín trong bạo, khác 傲娇 miệng cứng lòng mềm.
- 当托 giữa đám đông là làm chân gỗ, khác nhờ người mang hộ. 子弹时间 là hiệu ứng làm chậm thời gian, không phải “thời gian viên đạn”. 三板斧 thường là mấy chiêu tủ, trừ khi đang bổ búa. 降维打击 có thể hạ chiều thật trong khoa học viễn tưởng. 碰瓷 là ăn vạ, 肥羊 có thể là con mồi béo bở. 出生 trong lời chửi có thể nhại 畜生, khác khai sinh.
- Với 豹, 诗人, 啪, 拉矢, 翔, thử nghĩa con vật, thi sĩ, tiếng động, động tác bắn hoặc bay trước khi suy tiếng lóng. Xem quân và luật để gọi đúng môn cờ. 光阴岁月长河 có thể là “dòng thời gian”, tránh chồng “thời gian năm tháng”. Giữ tông kể, không ép mọi ngôi ba thành “y” hay đổi lời trang trọng sang suồng sã.


- Check names by Hanzi and context (单 Thiện, 解 Giải, 查 Tra, 区 Âu, 乐 Nhạc, 重 Trọng/Trùng). Keep established Western/IP spellings, drop transcription dots. For modern mainland 斤, use kg if “cân” misleads.
- Choose by scene. `方便` tiện/đi vệ sinh, `对象` người yêu/đối tượng, `便宜` rẻ/kiếm hời, `到底` rốt cuộc, `小心` cẩn thận, `大方` hào phóng/tự nhiên. Distinguish `夫人/妇人` phu nhân/phụ nữ, `欣慰/安慰` an lòng/an ủi, `器官/机关` cơ quan cơ thể/cơ quan hoặc cơ cấu. `人均` can mean ai nấy đều or bình quân đầu người.
- Use W2 senses and longest match for `深渊/影/有毒/高达`. Distinguish a name from a common sense (e.g. `高达` Gundam vs lên tới). For `祂` follow the book's Ngài rule. Choose Trẫm, Thần, Bản cung, bản tọa or lão phu by speaker. Follow profanity policy for slang and disguised words, never freeze them blindly.
- `未必是他让她走的` leaves agency open. `差点没摔倒，幸好扶住了门框` means a near fall. Keep `不是…而是`, distinguish `都不是`/`不都是`, read `自己` by scene viewpoint, and render vocative `<Name>+你` as direct 2nd-person address.
- In a proportion `一成` = 10%. `一成不变` means chẳng thay đổi. `一个时辰` = hai tiếng. `1亿` = 100 triệu. In counts `3.5W` = 35.000. `千万别` means tuyệt đối đừng.

### 6.2 From Japanese (ja -> vi)
- 発表させられた là bị bắt trình bày, khác 発表させてもらった được cho trình bày. Với 〜てくれた, hỏi ai làm giúp ai. 丈夫な鞄 là túi bền, không phải “túi ổn rồi” theo 大丈夫. Ruby cho biết cách đọc, chưa chốt chính tả Latin.
- ヒール化 trên võ đài biểu diễn là chuyển sang vai phản diện, không phải được hồi máu. So phép Heal và gót giày. トランプ có thể là bộ bài hoặc tên riêng. Xét thể lệ khi gặp ブービー. 駅弁大学 là cách gọi trường, khác suất cơm ga tàu.
- 人里 là khu dân cư, 三割引き giảm 30%, khác phép chia 割る. Giữ phân hệ 魔導/魔道, không mặc định tà. Đối hành động để phân Player với Prayer. Giữ mốc đổi cách đọc, giọng địa phương và kênh lồng. 〇〇, ―― hay ── có thể che tên, nối tên hoặc ngắt lời, đừng thay hàng loạt.


- Keep Hepburn names (Haruka, Shinjuku) and attested katakana names. Use a Hán–Việt reading only for a kanji name explicitly locked that way in a historical chronicle. Render `役割語` (`俺/僕/私/わし/お嬢様`) and `敬語` through address, rhythm and particles (ạ, nhé, đấy, chứ, nhỉ, đi, hả). Mark the shift to `呼び捨て`.
- `袋は大丈夫です` at checkout can decline a bag (“Không cần túi đâu ạ”). `大丈夫ですか` can ask “Có sao không?”. Check politeness and the reply for `結構`.
- Keep the tension between written meaning and spoken spell in `｜絶望の一撃《ラスト・ホープ》` per ruby_policy.
- `三割` = 30%. `三割引き` means giảm 30%. Check period and setting for `里` (about 3.93 km in Japan).
- `雨が降りそうだ` looks like rain (“Trông trời sắp mưa”). `雨が降るそうだ` reports it (“Nghe nói trời sẽ mưa”). `〜てしまう` can mark completion or regret. `マンション` is usually a chung cư. `テンションが高い` suggests phấn khích.

### 6.3 From Korean (ko -> vi)
- 방주 có thể là “phòng chủ” nếu cơ cấu xác nhận 房主, giữ “bang chủ” cho 幫主. 영주 đựng trong vò là “linh tửu” khi xác nhận 靈酒, khác “lĩnh chủ”. 유사 là “cát chảy” với 流沙, khác “tương tự”. 묵음 nhẩm thầm khác tên chiêu 默陰. Không tự dựng Hanja từ âm.
- Khi chỉ thời lượng, 일각 khoảng 15 phút, 반 시진 một giờ, 한 시진 hai giờ. 후기지수 là lớp trẻ xuất sắc trong võ lâm, không phải hậu ký. 성화 trong lời than khác tên riêng. Giữ mức che và trò chơi chữ X발 bên 시발점.
- 자네 chuyển sang 너 có thể đổi vai vế cố ý, riêng ~네 chưa định ngôi. Tách lời nói, ý nghĩ, truyền âm, hồi tưởng và kênh lồng. Nháy đơn còn có thể đánh dấu tước hoặc trích dẫn.


- Murim names require Hanja evidence and book convention (`화산파` may be Hoa Sơn phái). For modern/Hunter use established spellings (Kim, Lee, Park, Hunter, Dungeon, Guild) or Revised Romanization. In RoFan restore Western spellings only when verified.
- Express `반말/해요체/하십시오체/하오체/하게체` by voice, particles and address. `말을 놓다` can signal intimacy or conflict. Read `형/오빠/누나/언니/선배` through relationships. `오빠` alone proves neither romance nor kinship. `씨` may be warm.
- In `'이 녀석, 미쳤나?'` then `"네, 알겠습니다."` keep the insult private and the reply polite.
- `창문이 열려 있더라고요` → “Tôi thấy cửa sổ mở đấy ạ.” `창문이 열려 있대요` → “Nghe nói cửa sổ đang mở.” Do not invent an arrival.
- `기가 막히다` can express awe or outrage. `어이가 없다` usually conveys disbelief. `컨디션` thể trạng, `스펙` chỉ số/hồ sơ, `파이팅` cố lên. `1억 원` = 100 triệu won, `300만 원` = 3 triệu won. Keep won.

### 6.4 From English (en -> vi)
- not all là “không phải ai cũng”, khác none “không ai”. almost did là “suýt làm”, khác “đã làm”. they có thể chỉ một người. pull off a trick là làm được trò khó, pull off a glove là tháo găng. Xét hệ tầng, torch và boot theo cảnh và cách dùng Anh/Mỹ.
- Qua bản trung gian, đối cả lời dẫn, kính ngữ, tên, chính tả, viết hoa, they/him, đơn vị, chủ thể, phủ định, âm thanh và đính chính. Tả gân nổi trên lưng sinh vật thì giữ cả lưng lẫn gân, đừng rút thành “giống loài đi hai chân”. Cider, service, sweet potato và chuckle phải thử theo cảnh, không đoán theo quốc tịch.


- Keep personal names. Localize descriptive titles and skill names per book. Resolve I/you from directed CAST, forms of address, contractions, rank and tone. In impersonal LitRPG UI, `[You have leveled up!]` can be `[Đã lên cấp!]`. Keep explicit address for a speaking system or contrast.
- `A hooded figure … They raised the knife` → “Một bóng người trùm mũ … Bóng người đó giơ dao lên.” Preserve singular reference and hidden gender. “My sister” gives no age order.
- `I didn't say *you* broke it` → “Tôi đâu có nói chính cô làm hỏng” when address is established. Track the scope of only and preserve private irony in free indirect discourse.
- Split nested which/that clauses without changing the referent. Avoid forced passives. Keep “bị” for real adversity.
- Read would for habit, condition or future in the past. With needn't have done the action happened despite being unnecessary. With didn't need to check the scene.
- Keep the source unit unless metric localization is approved. Then round approximate heights naturally (six feet tall ≈ cao chừng mét tám). Check en-GB versus en-US for torch, boot, first floor and pants.

---

## 7. Target Verification Checklist (`W4`)

- [ ] Directed pair-wise pronoun matrix (`A -> B` ≠ `B -> A`) and all relationship shift triggers honored with `0` silent drift.
- [ ] Check quantities, intended senses, names and source-specific traps against §6.
- [ ] Clean NFC Vietnamese diacritics, function-first quote/bracket normalization (only normalize true spoken dialogue per book lock; keep channel/scene boundaries intact), `0` CJK punctuation or convert-ese (`một cách + adj`, `tiến hành + V`).
- [ ] Speech register matches genre and scene layer (modern dialogue vs archaic court vs system UI vs forum banter).
