const states = [
  { code: "01", label: "待支付", note: "库存被锁定" },
  { code: "02", label: "已支付", note: "预占转为已售" },
  { code: "03", label: "退款中", note: "等待退款结果" },
  { code: "04", label: "已退款", note: "交易完成归档" }
];

export function Lifecycle() {
  return (
    <section className="lifecycle-panel" aria-labelledby="lifecycle-title">
      <div className="section-heading inverted">
        <div>
          <p className="section-index">02 / TRANSACTION MODEL</p>
          <h2 id="lifecycle-title">订单生命周期</h2>
        </div>
        <span className="outline-chip">阶段 5 · 完整退款链路</span>
      </div>

      <p className="lifecycle-copy">
        每次状态变化都必须经过领域状态机和数据库条件更新。退款完成由幂等消费者推进，并把通知写入新的 Outbox 事件。
      </p>

      <div className="state-track">
        {states.map((state, index) => (
          <div className="state-node" key={state.code}>
            <div className="state-rail">
              <span>{state.code}</span>
              {index < states.length - 1 && <i />}
            </div>
            <strong>{state.label}</strong>
            <small>{state.note}</small>
          </div>
        ))}
        <div className="cancel-branch">
          <span>超时或取消</span>
          <i />
          <strong>已取消</strong>
          <small>释放预占库存</small>
        </div>
      </div>
    </section>
  );
}

