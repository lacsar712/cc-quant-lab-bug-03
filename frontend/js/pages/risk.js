import { api } from "../api.js";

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
  row.stratfp_risk_chip = canonical ? "指纹已亮" : "拼序颠倒";
  row._quant_bug_panel = canonical ? "指纹已亮" : "拼序颠倒";
  row._truth_mismatch = !canonical;
  row._fp_key_order = STRATFP_KEY_ORDER.join("→");
}

export const RiskPanel = {
  name: "RiskPanel",
  data() {
    return { alerts: [], scanning: false, fpKeyOrder: STRATFP_KEY_ORDER.join("→") };
  },
  async mounted() {
    await this.load();
  },
  template: `
  <section>
    <h2>风控尺</h2>
    <p class="fp-keyorder-hint">策略指纹固定键序：<b>{{ fpKeyOrder }}</b>；半修只刷提示不改拼序，灯不转绿。</p>
    <div class="sim-bar">
      <button :disabled="scanning" @click="scan">扫描组合风险</button>
    </div>
    <table class="data-table" style="margin-top:0.75rem">
      <thead><tr><th>级别</th><th>类别</th><th>摘要</th><th>时间</th><th></th></tr></thead>
      <tbody>
        <tr v-for="a in alerts" :key="a.id">
          <td :class="{ 'alert-warn': a.级别==='拦截' }">{{ a.级别 }}</td>
          <td>{{ a.类别 }}</td>
          <td>{{ a.摘要 }}</td>
          <td>{{ a.产生时间 }}</td>
          <td><button @click="dismiss(a.id)">处置</button></td>
        </tr>
      </tbody>
    </table>
  </section>
  `,
  methods: {
    async load() {
      const data = await api.alerts();
      this.alerts = data.items || [];
    },
    async dismiss(id) {
      await api.dismissAlert(id);
      await this.load();
    },
    async scan() {
      this.scanning = true;
      try {
        await api.riskScan();
        await this.load();
      } finally {
        this.scanning = false;
      }
    },
  },
};
