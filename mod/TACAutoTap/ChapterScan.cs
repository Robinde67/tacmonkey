// "chapters" for TAC Auto Tap: read all chapters (and their quests) from the active
// SRPG.EventQuestList component in memory—including off-screen pooled items—as "ok [JSON]".
// Read-only: presses nothing and scrolls nothing.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.Text;
using Il2CppInterop.Runtime;
using UnityEngine;
using BF = Il2CppSystem.Reflection.BindingFlags;

namespace TACAutoTap;

internal static class EventChapters
{
    private const BF Fields = BF.Instance | BF.Public | BF.NonPublic | BF.DeclaredOnly;

    private static List<string> _rowNames;

    public static string Read()
    {
        InitMasterLookup();
        _rowNames = null;

        var chapters = FindActive("SRPG.EventQuestList", "mItems")
                    ?? FindActive("SRPG.QuestList", "mItems")
                    ?? FindActive("SRPG.AdvanceQuestSelector", "mItems", "mChapterList", "mChapters")
                    ?? FindGenesisList()
                    ?? FindLibrary();
        if (chapters == null) return "notfound no active chapter or archive list";

        var sb = new StringBuilder("ok [");
        for (int i = 0; i < chapters.Count; i++)
        {
            if (i > 0) sb.Append(',');
            string row = (_rowNames != null && i < _rowNames.Count) ? _rowNames[i] : "";
            AppendChapter(sb, chapters[i], i, row);
        }
        return sb.Append(']').ToString();
    }

    private static List<Il2CppSystem.Object> FindActive(string fullName, params string[] hints)
    {
        var csType = Type.GetType(fullName + ", Assembly-CSharp");
        if (csType == null) return null;
        var t = Il2CppType.From(csType, false);
        if (t == null) return null;
        foreach (var o in UnityEngine.Object.FindObjectsOfType(t))
        {
            var mb = o.TryCast<MonoBehaviour>();
            if (mb == null || !mb.isActiveAndEnabled || !mb.gameObject.activeInHierarchy) continue;
            var list = ExtractItems(mb.Cast<Il2CppSystem.Object>(), hints);
            if (list != null && list.Count > 0) return list;
        }
        return null;
    }

    private static List<Il2CppSystem.Object> FindGenesisList()
    {
        var t = Il2CppType.Of<UnityEngine.UI.ScrollRect>();
        foreach (var o in UnityEngine.Object.FindObjectsOfType(t))
        {
            var sr = o.TryCast<UnityEngine.UI.ScrollRect>();
            if (sr == null || !sr.isActiveAndEnabled || !sr.gameObject.activeInHierarchy || sr.content == null) continue;
            if (!HasAncestor(sr.transform, "GenesisQuestSelector")) continue;
            var outList = new List<Il2CppSystem.Object>();
            for (int i = 0; i < sr.content.childCount; i++)
            {
                var child = sr.content.GetChild(i).gameObject;
                if (!child.activeSelf) continue;
                var unwrapped = UnwrapChapter(child.Cast<Il2CppSystem.Object>());
                if (unwrapped != null && unwrapped.Pointer != child.Pointer)
                    outList.Add(unwrapped);
            }
            if (outList.Count > 0) return outList;
        }
        return null;
    }

    private static List<Il2CppSystem.Object> FindLibrary()
    {
        var t = Il2CppType.From(typeof(SRPG.ContentController), false);
        if (t == null) return null;
        foreach (var o in UnityEngine.Object.FindObjectsOfType(t))
        {
            var cc = o.TryCast<SRPG.ContentController>();
            if (cc == null || !cc.isActiveAndEnabled || !cc.gameObject.activeInHierarchy) continue;
            if (!HasAncestor(cc.transform, "EventQuestLibrary")) continue;
            var archives = SRPG.GameManager.Instance?.Archives;
            if (archives != null && archives.Count > 0)
            {
                var all = new List<Il2CppSystem.Object>(archives.Count);
                foreach (var ar in archives)
                    if (ar != null) all.Add(ar.Cast<Il2CppSystem.Object>());
                if (all.Count > 0) return all;
            }
            var list = ExtractItems(cc.Cast<Il2CppSystem.Object>(), "m_Source", "mSource", "m_ParamList", "mParamList");
            if (list != null && list.Count > 0) return list;
        }
        return null;
    }

    private static bool HasAncestor(Transform t, string part)
    {
        for (; t != null; t = t.parent)
            if (t.name.Contains(part)) return true;
        return false;
    }

    private static List<Il2CppSystem.Object> ExtractItems(Il2CppSystem.Object comp, params string[] hints)
    {
        foreach (var hint in hints)
        {
            for (var t = comp.GetIl2CppType(); t != null; t = t.BaseType)
            {
                if ((t.FullName ?? "") == "System.Object") break;
                var f = t.GetField(hint, Fields);
                if (f == null) continue;
                var v = f.GetValue(comp);
                var items = AsList(v) ?? InnerList(v);
                if (items != null && items.Count > 0)
                {
                    _rowNames = items.ConvertAll(x => AsGameObject(x)?.name.Replace("(Clone)", "").Trim() ?? "");
                    return items.ConvertAll(UnwrapChapter);
                }
            }
        }
        for (var t = comp.GetIl2CppType(); t != null; t = t.BaseType)
        {
            var full = t.FullName ?? "";
            if (full.StartsWith("UnityEngine.") || full == "System.Object") break;
            foreach (var f in t.GetFields(Fields))
            {
                try
                {
                    var v = f.GetValue(comp);
                    var items = AsList(v) ?? InnerList(v);
                    if (items == null || items.Count == 0) continue;
                    var unwrapped = items.ConvertAll(UnwrapChapter);
                    var elemName = unwrapped[0].GetIl2CppType().FullName ?? "";
                    if (elemName.Contains("ChapterParam") || elemName.Contains("ArchiveParam") ||
                        elemName.Contains("Genesis"))
                    {
                        _rowNames = items.ConvertAll(x => AsGameObject(x)?.name.Replace("(Clone)", "").Trim() ?? "");
                        return unwrapped;
                    }
                }
                catch { }
            }
        }
        return null;
    }

    private static List<Il2CppSystem.Object> InnerList(Il2CppSystem.Object v)
    {
        if (v == null) return null;
        for (var t = v.GetIl2CppType(); t != null; t = t.BaseType)
        {
            if ((t.FullName ?? "") == "System.Object") break;
            foreach (var f in t.GetFields(Fields))
            {
                try
                {
                    var items = AsList(f.GetValue(v));
                    if (items != null && items.Count > 0) return items;
                }
                catch { }
            }
        }
        return null;
    }

    private static GameObject AsGameObject(Il2CppSystem.Object item)
    {
        if (item == null) return null;
        var fn = item.GetIl2CppType().FullName ?? "";
        if (fn == "UnityEngine.GameObject") return new GameObject(item.Pointer);
        var comp = item.TryCast<Component>();
        return comp != null ? comp.gameObject : null;
    }

    private static Il2CppSystem.Object UnwrapChapter(Il2CppSystem.Object item)
    {
        if (item == null) return null;
        var type = item.GetIl2CppType();
        var fn = type.FullName ?? "";
        if (fn.Contains("ChapterParam") || fn.Contains("ArchiveParam")) return item;

        var go = AsGameObject(item);
        if (go != null)
        {
            var dsChapter = DataSource.FindDataOfClass<SRPG.ChapterParam>(go, null);
            if (dsChapter != null) return dsChapter.Cast<Il2CppSystem.Object>();
            var dsQuest = DataSource.FindDataOfClass<SRPG.QuestParam>(go, null);
            if (dsQuest != null) return dsQuest.Cast<Il2CppSystem.Object>();

            foreach (var c in go.GetComponentsInChildren<Component>(true))
            {
                if (c == null) continue;
                var ct = c.GetIl2CppType();
                var ns = ct.Namespace ?? "";
                if (ns.StartsWith("UnityEngine") || ns.StartsWith("TMPro")) continue;
                var found = FindParamField(c.Cast<Il2CppSystem.Object>(), ct);
                if (found != null) return found;
            }
            var rowId = go.name.Replace("(Clone)", "").Trim();
            var master = FindChapterInMaster(rowId);
            if (master != null) return master;
            return item;
        }

        return FindParamField(item, type) ?? item;
    }

    private static Dictionary<string, Il2CppSystem.Object> _chapterById;
    private static Dictionary<string, List<Il2CppSystem.Object>> _questsByChapter;

    private static void InitMasterLookup()
    {
        _chapterById = new Dictionary<string, Il2CppSystem.Object>(StringComparer.OrdinalIgnoreCase);
        _questsByChapter = new Dictionary<string, List<Il2CppSystem.Object>>(StringComparer.OrdinalIgnoreCase);
        try
        {
            var gm = SRPG.GameManager.Instance;
            if (gm == null) return;

            if (gm.Chapters != null)
                foreach (var ch in gm.Chapters)
                    if (ch != null && !string.IsNullOrEmpty(ch.iname) && !_chapterById.ContainsKey(ch.iname))
                        _chapterById[ch.iname] = ch.Cast<Il2CppSystem.Object>();

            if (gm.Archives != null)
                foreach (var ar in gm.Archives)
                    if (ar != null && !string.IsNullOrEmpty(ar.iname) && !_chapterById.ContainsKey(ar.iname))
                        _chapterById[ar.iname] = ar.Cast<Il2CppSystem.Object>();

            if (gm.Quests != null)
                foreach (var q in gm.Quests)
                {
                    if (q == null || string.IsNullOrEmpty(q.ChapterID)) continue;
                    if (!_questsByChapter.TryGetValue(q.ChapterID, out var bucket))
                        _questsByChapter[q.ChapterID] = bucket = new List<Il2CppSystem.Object>();
                    bucket.Add(q.Cast<Il2CppSystem.Object>());
                }
        }
        catch (Exception e)
        {
            Plugin.L.LogWarning($"EventChapters.InitMasterLookup failed: {e}");
        }
    }

    private static Il2CppSystem.Object FindChapterInMaster(string iname)
    {
        if (string.IsNullOrEmpty(iname) || _chapterById == null) return null;
        return _chapterById.TryGetValue(iname, out var ch) ? ch : null;
    }

    private static Il2CppSystem.Object FindParamField(Il2CppSystem.Object obj, Il2CppSystem.Type type, int depth = 2)
    {
        if (obj == null || depth <= 0) return null;
        for (var t = type; t != null; t = t.BaseType)
        {
            var full = t.FullName ?? "";
            if (full.StartsWith("UnityEngine.") || full == "System.Object") break;
            foreach (var f in t.GetFields(Fields))
            {
                try
                {
                    var ft = f.FieldType;
                    var ftn = ft.FullName ?? "";
                    if (ftn.Contains("ChapterParam") || ftn.Contains("ArchiveParam"))
                    {
                        var v = f.GetValue(obj);
                        if (v != null) return v;
                    }
                    else if (depth > 1 && !ft.IsValueType && !ftn.StartsWith("UnityEngine.") &&
                             !ftn.StartsWith("System.") && !ftn.StartsWith("Il2CppSystem."))
                    {
                        var v = f.GetValue(obj);
                        if (v == null) continue;
                        var inner = FindParamField(v, v.GetIl2CppType(), depth - 1);
                        if (inner != null) return inner;
                    }
                }
                catch { }
            }
        }
        return null;
    }

    private static List<Il2CppSystem.Object> AsList(Il2CppSystem.Object v)
    {
        if (v == null) return null;
        var ilist = v.TryCast<Il2CppSystem.Collections.IList>();
        var icoll = v.TryCast<Il2CppSystem.Collections.ICollection>();
        if (ilist != null && icoll != null)
        {
            int count = icoll.Count;
            if (count <= 0 || count > 20000) return null;
            var res = new List<Il2CppSystem.Object>(count);
            for (int i = 0; i < count; i++)
            {
                var item = ilist[i];
                if (item != null) res.Add(item);
            }
            return res;
        }
        var vt = v.GetIl2CppType();
        var countProp = vt.GetProperty("Count") ?? vt.GetProperty("Length");
        var getItem = vt.GetMethod("get_Item");
        if (countProp == null || getItem == null) return null;
        var countObj = countProp.GetValue(v);
        if (countObj == null) return null;
        int n = countObj.Unbox<int>();
        if (n <= 0 || n > 20000) return null;
        var outList = new List<Il2CppSystem.Object>(n);
        var idx = new Il2CppSystem.Object[1];
        for (int i = 0; i < n; i++)
        {
            idx[0] = i;
            var item = getItem.Invoke(v, idx);
            if (item != null) outList.Add(item);
        }
        return outList;
    }

    private static void AppendChapter(StringBuilder sb, Il2CppSystem.Object ch, int index, string row)
    {
        var type = ch.GetIl2CppType();
        var go = AsGameObject(ch);
        if (string.IsNullOrEmpty(row) && go != null) row = go.name.Replace("(Clone)", "").Trim();
        string id = "";
        string name = "";

        var qpRow = ch.TryCast<SRPG.QuestParam>();
        if (qpRow != null)
        {
            sb.Append("{\"i\":").Append(index)
              .Append(",\"row\":").Append(UiQuery.JsonPublic(row))
              .Append(",\"id\":").Append(UiQuery.JsonPublic(qpRow.ChapterID ?? ""))
              .Append(",\"name\":\"\"")
              .Append(",\"quests\":[");
            AppendQuest(sb, ch);
            sb.Append("]}");
            return;
        }

        string questKey = "";
        bool isOpen = true;
        var cp = ch.TryCast<SRPG.ChapterParam>();
        var sp = ch.TryCast<SRPG.SectionParam>();
        var ap = ch.TryCast<SRPG.ArchiveParam>();
        List<Il2CppSystem.Object> quests = null;
        if (ap != null)
        {
            var pd = SRPG.GameManager.Instance?.Player;
            isOpen = pd != null && pd.IsQuestArchiveOpen(ap.iname);
            var areas = ap.area_inames;
            if (areas != null && areas.Count > 0 && !string.IsNullOrEmpty(areas[0]))
                id = areas[0];
            else if (!string.IsNullOrEmpty(ap.area_iname_multi))
                id = ap.area_iname_multi;
            else
                id = ap.iname ?? "";

            if (!string.IsNullOrEmpty(id) && _chapterById != null && _chapterById.TryGetValue(id, out var linked))
            {
                var lcp = linked.TryCast<SRPG.ChapterParam>();
                if (lcp != null && !string.IsNullOrEmpty(lcp.name)) name = lcp.name;
            }
            if (areas != null && areas.Count > 0 && _questsByChapter != null)
            {
                var combined = new List<Il2CppSystem.Object>();
                for (int a = 0; a < areas.Count; a++)
                    if (!string.IsNullOrEmpty(areas[a]) && _questsByChapter.TryGetValue(areas[a], out var qList))
                        combined.AddRange(qList);
                if (combined.Count > 0) quests = combined;
            }
        }
        else if (cp != null) { id = cp.iname ?? ""; name = cp.name ?? ""; }
        else if (sp != null) { id = sp.iname ?? ""; name = sp.name ?? ""; }
        else if (go != null) { id = go.name.Replace("(Clone)", "").Trim(); name = UiQuery.LabelOfPublic(go); }
        else
        {
            id = StrField(ch, type, "mIname", "iname", "id", "chapter_iname", "mChapterIname");
            name = StrField(ch, type, "mName", "name", "title");
            questKey = StrField(ch, type, "mAreaId", "areaId", "mChapterId", "chapterId");
        }
        if (string.IsNullOrEmpty(questKey)) questKey = id;

        sb.Append("{\"i\":").Append(index)
          .Append(",\"row\":").Append(UiQuery.JsonPublic(row))
          .Append(",\"id\":").Append(UiQuery.JsonPublic(id))
          .Append(",\"name\":").Append(UiQuery.JsonPublic(name))
          .Append(",\"open\":").Append(isOpen ? "true" : "false")
          .Append(",\"quests\":[");

        if (quests == null && !string.IsNullOrEmpty(questKey) && _questsByChapter != null)
            _questsByChapter.TryGetValue(questKey, out quests);

        if (quests != null)
        {
            for (int q = 0; q < quests.Count; q++)
            {
                if (q > 0) sb.Append(',');
                AppendQuest(sb, quests[q]);
            }
        }
        sb.Append("]}");
    }

    private static void AppendQuest(StringBuilder sb, Il2CppSystem.Object q)
    {
        var qp = q.TryCast<SRPG.QuestParam>();
        if (qp != null)
        {
            int qAp = (int)qp.point;
            int qLimit = qp.GetChallangeLimit();
            int qUsed = qp.GetChallangeCount();
            if (qLimit <= 0)
            {
                qLimit = qp.GetChapterChallangeLimit();
                qUsed = qp.GetChapterChallangeCount();
            }
            if (qLimit <= 0) qLimit = qp.dailyCount;
            sb.Append("{\"id\":").Append(UiQuery.JsonPublic(qp.iname ?? ""))
              .Append(",\"title\":").Append(UiQuery.JsonPublic(qp.title ?? ""))
              .Append(",\"name\":").Append(UiQuery.JsonPublic(qp.name ?? ""))
              .Append(",\"ap\":").Append(qAp.ToString(CultureInfo.InvariantCulture))
              .Append(",\"used\":").Append(qUsed.ToString(CultureInfo.InvariantCulture))
              .Append(",\"limit\":").Append(qLimit.ToString(CultureInfo.InvariantCulture))
              .Append('}');
            return;
        }
        var type = q.GetIl2CppType();
        string id = StrField(q, type, "iname", "mIname", "id");
        string title = StrField(q, type, "title", "mTitle");
        string name = StrField(q, type, "name", "mName");
        int ap = IntField(q, type, "RequiredAp", "ap", "mAp", "point");
        int limit = IntField(q, type, "dailyCount", "challengeLimit", "mDailyCount", "mChallengeLimit");
        sb.Append("{\"id\":").Append(UiQuery.JsonPublic(id))
          .Append(",\"title\":").Append(UiQuery.JsonPublic(title))
          .Append(",\"name\":").Append(UiQuery.JsonPublic(name))
          .Append(",\"ap\":").Append(ap.ToString(CultureInfo.InvariantCulture))
          .Append(",\"limit\":").Append(limit.ToString(CultureInfo.InvariantCulture))
          .Append('}');
    }

    private static string StrField(Il2CppSystem.Object obj, Il2CppSystem.Type type, params string[] names)
    {
        foreach (var want in names)
        {
            for (var t = type; t != null; t = t.BaseType)
            {
                if ((t.FullName ?? "") == "System.Object") break;
                var f = t.GetField(want, Fields);
                if (f != null && (f.FieldType.FullName ?? "") == "System.String")
                {
                    var s = f.GetValue(obj)?.ToString();
                    if (!string.IsNullOrEmpty(s)) return s;
                }
                var p = t.GetProperty(want, Fields);
                if (p != null && (p.PropertyType.FullName ?? "") == "System.String")
                {
                    var s = p.GetValue(obj)?.ToString();
                    if (!string.IsNullOrEmpty(s)) return s;
                }
            }
        }
        return "";
    }

    private static int IntField(Il2CppSystem.Object obj, Il2CppSystem.Type type, params string[] names)
    {
        foreach (var want in names)
        {
            for (var t = type; t != null; t = t.BaseType)
            {
                if ((t.FullName ?? "") == "System.Object") break;
                var f = t.GetField(want, Fields);
                if (f != null && (f.FieldType.FullName ?? "") == "System.Int32")
                {
                    var v = f.GetValue(obj);
                    if (v != null) return v.Unbox<int>();
                }
                var p = t.GetProperty(want, Fields);
                if (p != null && (p.PropertyType.FullName ?? "") == "System.Int32")
                {
                    var v = p.GetValue(obj);
                    if (v != null) return v.Unbox<int>();
                }
            }
        }
        return 0;
    }
}

