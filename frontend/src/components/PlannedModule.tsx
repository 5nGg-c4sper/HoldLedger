import type { NavigationItem } from "../types";
import { Icon } from "./Icon";

interface PlannedModuleProps {
  item: NavigationItem;
  onBack: () => void;
}

export function PlannedModule({ item, onBack }: PlannedModuleProps) {
  return (
    <div className="planned-page">
      <p className="section-index">PLANNED MODULE / STAGE {item.stage}</p>
      <div className="planned-icon">
        <Icon name={item.icon} />
      </div>
      <h1>{item.label}</h1>
      <p>
        该模块将在阶段 {item.stage} 接入真实业务表和用例。当前页面不展示占位业务数据，避免把设计壳误认为已完成能力。
      </p>
      <button className="primary-button" type="button" onClick={onBack}>
        返回运行概览
        <Icon name="arrow" />
      </button>
    </div>
  );
}

