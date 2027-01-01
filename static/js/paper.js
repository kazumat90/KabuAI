const $ = id => document.getElementById(id);

const formatter = new Intl.NumberFormat("ja-JP", {
    style: "currency",
    currency: "JPY",
    maximumFractionDigits: 2
});

function money(value) {

    return value == null
        ? "--"
        : formatter.format(value);
}

function setMoney(id, value, signed = false) {

    const element = $(id);

    element.textContent =
        (signed && value > 0 ? "+" : "")
        + money(value);

    element.classList.toggle(
        "positive",
        signed && value > 0
    );

    element.classList.toggle(
        "negative",
        signed && value < 0
    );
}

function dateTime(value) {

    if (!value) return "--";

    return new Date(value).toLocaleString(
        "ja-JP",
        { timeZone: "Asia/Tokyo" }
    );
}

function renderTable(id, columns, rows) {

    const container = $(id);

    container.replaceChildren();

    if (!rows.length) {

        const message = document.createElement("p");

        message.className = "muted";
        message.textContent = "データがありません";

        container.appendChild(message);

        return;
    }

    const wrapper = document.createElement("div");

    wrapper.className = "table-scroll";

    const table = document.createElement("table");

    const head = table.createTHead().insertRow();

    for (const column of columns) {

        const th = document.createElement("th");

        th.textContent = column[0];

        head.appendChild(th);
    }

    const body = table.createTBody();

    for (const row of rows) {

        const tr = body.insertRow();

        for (const column of columns) {

            const td = tr.insertCell();

            const value = row[column[1]];

            td.textContent = column[2]
                ? column[2](value)
                : value ?? "--";

            if (["realized_pnl", "unrealized_pnl"].includes(column[1])) {

                td.className = value > 0
                    ? "positive"
                    : value < 0
                    ? "negative"
                    : "";
            }
        }
    }

    wrapper.appendChild(table);
    container.appendChild(wrapper);
}

function drawChart(ledger, canvasId = "cash-chart") {

    const canvas = $(canvasId);
    const ctx = canvas.getContext("2d");

    const width = canvas.clientWidth;
    const height = 220;
    const dpr = window.devicePixelRatio || 1;

    canvas.width = width * dpr;
    canvas.height = height * dpr;

    ctx.scale(dpr, dpr);

    const rows = [...ledger].reverse();

    if (!rows.length) return;

    const values = rows.map(
        row => row.balance_after
    );

    const min = Math.min(...values);
    const max = Math.max(...values);
    const range = Math.max(max - min, 1);

    const left = 85;
    const right = Math.max(left + 1, width - 15);
    const top = 15;
    const bottom = height - 30;

    ctx.font = "11px sans-serif";

    for (let i = 0; i <= 4; i++) {

        const y = top + (bottom - top) * i / 4;

        ctx.strokeStyle = "#263244";

        ctx.beginPath();
        ctx.moveTo(left, y);
        ctx.lineTo(right, y);
        ctx.stroke();

        ctx.fillStyle = "#94a3b8";

        ctx.fillText(
            money(max - range * i / 4),
            0,
            y + 4
        );
    }

    ctx.strokeStyle = "#60a5fa";
    ctx.lineWidth = 2;

    ctx.beginPath();

    values.forEach((value, index) => {

        const x = left
            + (right - left)
            * index
            / Math.max(values.length - 1, 1);

        const y = bottom
            - (bottom - top)
            * (value - min)
            / range;

        if (index === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
    });

    ctx.stroke();

    if (values.length === 1) {

        ctx.fillStyle = "#60a5fa";

        ctx.beginPath();
        ctx.arc(left, bottom, 4, 0, Math.PI * 2);
        ctx.fill();
    }
}

let busy = false;

async function refresh() {

    if (busy) return;

    busy = true;

    try {

        const response = await fetch(
            "/api/paper/dashboard",
            { cache: "no-store" }
        );

        const data = await response.json();

        if (!response.ok || !data.success) {

            throw new Error(
                data.message || "取得失敗"
            );
        }

        const account = data.account;

        setMoney("market-equity", account.market_equity);
        setMoney("market-value", account.market_value);
        setMoney("unrealized-pnl", account.unrealized_pnl, true);

        const valuationLabels = {
            CURRENT: "最新時価評価",
            FLAT: "保有株式なし",
            STALE: "時価評価の更新待ち",
            UNAVAILABLE: "時価評価データなし"
        };

        $("valuation-status").textContent =
            (valuationLabels[account.valuation_status] || "--")
            + (account.valuation_at
                ? " / " + dateTime(account.valuation_at)
                : "");

        setMoney("equity", account.book_equity);
        setMoney("cash", account.cash_balance);
        setMoney("available", account.available_cash);
        setMoney("reserved", account.reserved_cash);
        setMoney("pnl", account.realized_pnl, true);
        setMoney("daily-pnl", account.daily_realized_pnl, true);

        renderTable("positions", [
            ["銘柄", "symbol"],
            ["名称", "symbol_name"],
            ["数量", "quantity"],
            ["平均取得単価", "average_price", money],
            ["取得原価", "acquisition_cost", money],
            ["現在値", "current_price", money],
            ["時価", "market_value", money],
            ["含み損益", "unrealized_pnl", money],
            ["損益率", "unrealized_pnl_rate",
                value => value == null
                    ? "--"
                    : value.toFixed(2) + "%"]
        ], data.positions);

        renderTable("buy-orders", [
            ["ID", "id"],
            ["銘柄", "symbol"],
            ["数量", "quantity"],
            ["約定数", "filled_quantity"],
            ["指値", "limit_price", money],
            ["損切り", "stop_price", money],
            ["利確", "target_price", money],
            ["状態", "status"]
        ], data.buy_orders);

        renderTable("sell-orders", [
            ["ID", "id"],
            ["銘柄", "symbol"],
            ["数量", "quantity"],
            ["約定数", "filled_quantity"],
            ["注文種別", "order_type"],
            ["売却理由", "reason"],
            ["状態", "status"]
        ], data.sell_orders);

        renderTable("fills", [
            ["約定日時", "executed_at", dateTime],
            ["銘柄", "symbol"],
            ["売買", "side"],
            ["数量", "quantity"],
            ["価格", "price", money],
            ["約定金額", "gross_amount", money],
            ["実現損益", "realized_pnl", money],
            ["データ元", "source"]
        ], data.fills);

        renderTable("ledger", [
            ["日時", "created_at", dateTime],
            ["区分", "event_type"],
            ["増減額", "cash_delta", money],
            ["残高", "balance_after", money]
        ], data.ledger);

        drawChart(data.ledger);

        const equityHistory = (
            data.valuation_history || []
        ).filter(row =>
            row.valuation_ready
            && row.market_equity != null
        ).map(row => ({
            balance_after: row.market_equity
        }));

        drawChart(equityHistory, "equity-chart");

        $("updated").textContent =
            "最終更新: " + dateTime(account.snapshot_at);

        $("error").hidden = true;

    } catch (error) {

        $("error").textContent = error.message;
        $("error").hidden = false;

        $("updated").textContent =
            "更新失敗：表示中の情報は前回取得時点のものです";

    } finally {

        busy = false;
    }
}

$("refresh").addEventListener("click", refresh);

refresh();

setInterval(refresh, 5000);
