export const specialLeaveLabels = {
  sick_leave: "Pushim mjekësor",
  unpaid_leave: "Pushim pa pagesë",
  maternity_leave: "Pushim i lehonisë",
  paternity_leave: "Pushim i atësisë",
  marriage_leave: "Pushim martese",
  bereavement_leave: "Rast vdekje",
} as const

export type SpecialLeaveType = keyof typeof specialLeaveLabels
