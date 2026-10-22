export type GoalStatus = "ACTIVE" | "PAUSED" | "CANCELLED" | "COMPLETED";

export type DurableGoal = {
  id: string;
  session_id: string;
  status: GoalStatus;
  revision: number;
  task_count: number;
  last_task_id?: string;
  last_task_status?: string;
  created_at: string;
  updated_at: string;
};
