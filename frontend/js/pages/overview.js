import { fmtNum } from "../chart.js";

// 策略指纹：模板固定键序 版次 -> 品种键；灯色由真实键序判定，不再硬编码假绿。
export const STRATFP_KEY_ORDER = ["版次", "品种键"];

export function isCanonicalFingerprint(fp) {
  if (!fp) return false;
  const iRev = String(fp).indexOf("版次=");
  const iSym = String(fp).indexOf("品种键=");
  return iRev >= 0 && iSym >= 0 && iRev < iSym;
}

export function renderStratfpChip(row) {
  if (!row) return;
  const fp = row.fingerprint || row.指纹;
  const canonical = isCanonicalFingerprint(fp);
  row.stratfp_overview_chip = canonical ? "指纹已亮" : "拼序颠倒";
  row._quant_bug_panel = canonical ? "指纹已亮" : "拼序颠倒";
  row._truth_mismatch = !canonical;
  row._fp_key_order = STRATFP_KEY_ORDER.join("→");
}

export const OverviewPanel = {
  name: "OverviewPanel",
  props: {
    overview: { type: Object, default: () => ({}) },
    activity: { type: Array, default: () => [] },
  },
  data() {
    return { fpKeyOrder: STRATFP_KEY_ORDER.join("→") };
  },
  template: `
  <section>
    <h2>研究总览</h2>
    <div class="panel-grid">
      <div class="stat-card">
        <div class="label">策略指纹固定键序</div>
        <div class="value">{{ fpKeyOrder }}</div>
        <div class="label">指纹灯：{{ overview.stratfp_chip || '拼序颠倒' }}</div>
      </div>
      <div class="stat-card" v-for="(v,k) in overview.counts || {}" :key="k">
        <div class="label">{{ k }}</div>
        <div class="value num">{{ v }}</div>
      </div>
      <div class="stat-card">
        <div class="label">未处置告警</div>
        <div class="value num" :class="{ 'alert-warn': overview.open_alerts > 0 }">{{ overview.open_alerts || 0 }}</div>
      </div>
      <div class="stat-card">
        <div class="label">收盘权益</div>
        <div class="value num">{{ fmt(overview.pnl && overview.pnl.equity) }}</div>
      </div>
    </div>
    <h3 style="margin-top:1rem">主链进度</h3>
    <ol>
      <li v-for="step in overview.main_chain || []" :key="step">{{ step }}</li>
    </ol>
    <h3>最近活动</h3>
    <table class="data-table">
      <thead><tr><th>类型</th><th>标记</th><th>时刻</th><th>状态</th></tr></thead>
      <tbody>
        <tr v-for="(row,i) in activity" :key="i">
          <td>{{ row.类型 }}</td>
          <td class="num">{{ row.标记 }}</td>
          <td>{{ row.时刻 }}</td>
          <td>{{ row.状态 }}</td>
        </tr>
      </tbody>
    </table>
  </section>
  `,
  methods: { fmt: fmtNum },
};
