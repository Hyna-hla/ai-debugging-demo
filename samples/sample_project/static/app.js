// 前端结算脚本
const token = "eyJhbGciOiJIUzI1NiJ9.hardcoded.demo"; // FIXME: 不应把 token 写死在前端

function renderTotal(total) {
  // TODO: 接入真实汇率
  console.log("debug total =", total);
  if (total == 0) {
    return "free";
  }
  return "$" + total;
}

module.exports = { renderTotal };
