// What the battle on screen will drop (1.3.6, for "Retreat until a ticked unit drops").
// The game draws the drops as it starts a battle and keeps them on the units that carry them, so
// they can be read about a second after Go. Reads only: nothing in the battle is changed.
//   drops -> ok {"quest":ID,"title":..,"btlid":N,"started":BOOL,"units":[{"i","name","side","dead",
//            "gained","items":[{"id","name","num","kind"}]}]}
//   btlid is a new number for each battle; while one loads it is 0 or the units aren't there yet.
//   After a battle the old one stays until the next: compare btlid.
//   battle -> ok {"btlid":N,"started":BOOL,"over":BOOL,"auto":BOOL,"multi":BOOL,"shown":BOOL,"asked":BOOL}
//   over: its result is being sent or was (the results screen). auto: the battle plays itself;
//   shown / asked: what the auto button shows, and a switch the battle hasn't taken yet.
// This is the one file that uses the game's own classes. If a game update changes them, these two
// answer "err ..." and everything else in the mod still works.
using System;
using System.Text;
using SRPG;

namespace TACAutoTap;

internal static class BattleDrops
{
    private static string Q(string s) => "\"" + (s ?? "").Replace("\\", "\\\\").Replace("\"", "\\\"").Replace("\n", " ") + "\"";
    private static string Try(Func<string> f) { try { return f(); } catch (Exception e) { return Q("err " + e.GetType().Name); } }
    private static string B(bool b) => b ? "true" : "false";

    public static string State()
    {
        var scene = SceneBattle.Instance;
        if (scene == null) return "none no battle scene";
        var core = scene.mBattle;
        if (core == null) return "none no battle yet";
        return "ok {\"btlid\":" + core.BtlID +
               ",\"started\":" + B(scene.QuestStart) +
               ",\"over\":" + B(scene.mQuestResultSending || scene.mQuestResultSent) +
               ",\"auto\":" + B(core.IsAutoBattle) +
               ",\"multi\":" + B(core.IsMultiPlay || core.IsMultiVersus || core.IsMultiTower) +
               ",\"shown\":" + Try(() => B(SceneBattle.Instance.IsAutoForDisplay)) +
               ",\"asked\":" + Try(() => B(core.RequestAutoBattle)) + "}";
    }

    public static string Read()
    {
        var scene = SceneBattle.Instance;
        if (scene == null) return "none no battle scene";
        var core = scene.mBattle;
        if (core == null) return "none no battle yet";
        var sb = new StringBuilder("ok {");
        sb.Append("\"quest\":").Append(Try(() => Q(core.GetQuest()?.iname)));
        sb.Append(",\"title\":").Append(Try(() => Q(core.GetQuest()?.title + " / " + core.GetQuest()?.name)));
        sb.Append(",\"btlid\":").Append(Try(() => core.BtlID.ToString()));
        sb.Append(",\"started\":").Append(Try(() => B(scene.QuestStart)));
        sb.Append(",\"units\":[");
        var all = core.AllUnits;
        for (var i = 0; all != null && i < all.Count; i++)
        {
            var u = all[i];
            if (i > 0) sb.Append(',');
            sb.Append("{\"i\":").Append(i);
            sb.Append(",\"name\":").Append(Try(() => Q(u.UnitName)));
            sb.Append(",\"side\":").Append(Try(() => Q(u.Side.ToString())));
            sb.Append(",\"dead\":").Append(Try(() => B(u.IsDead)));
            sb.Append(",\"gained\":").Append(Try(() => B(u.Drop.gained)));
            sb.Append(",\"items\":[");
            var items = u.Drop?.items;
            for (var k = 0; items != null && k < items.Count; k++)
            {
                var d = items[k];
                if (k > 0) sb.Append(',');
                sb.Append("{\"id\":").Append(Try(() => Q(d.Iname)));
                sb.Append(",\"name\":").Append(Try(() => Q(d.itemParam?.name)));
                sb.Append(",\"num\":").Append(Try(() => ((int)d.num).ToString()));
                sb.Append(",\"kind\":").Append(Try(() => Q(d.BattleRewardType.ToString()))).Append('}');
            }
            sb.Append("]}");
        }
        return sb.Append("]}").ToString();
    }
}
