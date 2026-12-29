const $ = id => document.getElementById(id);

document.querySelectorAll(".nav-item").forEach(button => {
    button.addEventListener("click", () => {
        document.querySelectorAll(".nav-item").forEach(item => {
            item.classList.remove("active");
        });

        document.querySelectorAll(".page").forEach(page => {
            page.classList.remove("active");
        });

        button.classList.add("active");
        $(button.dataset.page).classList.add("active");
        $("page-title").textContent = button.textContent;
    });
});

function updateClock() {
    $("clock").textContent = new Date().toLocaleString("ja-JP", {
        timeZone: "Asia/Tokyo"
    });
}

async function updateStatus() {
    const badge = $("server-status");

    try {
        const response = await fetch("/api/status", {
            cache: "no-store"
        });

        if (!response.ok) {
            throw new Error("HTTP " + response.status);
        }

        const data = await response.json();

        badge.textContent = "ONLINE";
        badge.className = "badge online";

        $("api-status").textContent =
            data.api_connected ? "認証済み" : "未接続";

        $("api-status").className =
            "value " +
            (data.api_connected ? "success" : "warning");

        $("mode").textContent = data.mode;
        $("stock-count").textContent = data.stock_count;
        $("candidate-count").textContent = data.candidate_count;
        $("last-scan").textContent = data.last_scan || "未実行";

        $("system-log").textContent =
            "[INFO] Python server is running.\n" +
            "[INFO] Mode: " + data.mode + "\n" +
            "[INFO] Uptime: " + data.uptime + " sec\n" +
            "[INFO] API: " +
            (data.api_connected ? "Connected" : "Not connected");

    } catch (error) {
        badge.textContent = "OFFLINE";
        badge.className = "badge offline";

        $("api-status").textContent = "確認不能";
        $("system-log").textContent =
            "[ERROR] Server connection failed.";
    }
}

updateClock();
updateStatus();

setInterval(updateClock, 1000);
setInterval(updateStatus, 5000);

async function loadSettings() {
    try {
        const response = await fetch("/api/settings", {
            cache: "no-store"
        });

        if (!response.ok) {
            throw new Error("HTTP " + response.status);
        }

        const data = await response.json();

        $("setting-url").value = data.base_url;
        $("setting-timeout").value = data.timeout;

        $("setting-password").textContent =
            data.password_configured ? "設定済み" : "未設定";

        $("setting-password").className =
            "setting-value " +
            (data.password_configured ? "success" : "warning");

        $("setting-enabled").textContent =
            data.api_enabled ? "有効" : "無効";

        $("setting-enabled").className =
            data.api_enabled ? "success" : "warning";

        $("setting-mode").textContent = data.trading_mode;
        $("setting-mode").className = "accent";

    } catch (error) {
        $("setting-url").value = "";
        $("setting-timeout").value = "";
        $("setting-password").textContent = "取得失敗";
        $("setting-password").className = "setting-value warning";
        $("setting-enabled").textContent = "確認不能";
        $("setting-mode").textContent = "確認不能";
        console.error("Settings load failed:", error);
    }
}

document.querySelector('[data-page="settings"]')
    .addEventListener("click", loadSettings);


async function testConnection() {

    const button = $("connect-button");
    const result = $("connect-result");

    button.disabled = true;
    button.textContent = "接続確認中...";

    result.className = "connect-result loading";
    result.textContent = "接続状態を確認しています...";

    try {

        const response = await fetch("/api/connect", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({})
        });

        const data = await response.json();

        if (response.ok && data.success) {
            result.className = "connect-result success";
        } else {
            result.className = "connect-result error";
        }

        result.textContent = data.message;

        await updateStatus();

    } catch (error) {

        result.className = "connect-result error";
        result.textContent = "Pythonサーバーとの通信に失敗しました";

    } finally {

        button.disabled = false;
        button.textContent = "接続テスト";

    }
}

$("connect-button").addEventListener("click", testConnection);



/* Ranking */

function formatNumber(value, digits = 2) {

    if (
        value === null ||
        value === undefined ||
        value === "" ||
        !Number.isFinite(Number(value))
    ) {
        return "-";
    }

    return Number(value).toLocaleString("ja-JP", {
        maximumFractionDigits: digits
    });
}

function addRankingCell(tr, value, className = "") {

    const td = document.createElement("td");

    td.textContent = value ?? "-";
    td.className = className;

    tr.appendChild(td);
}

function changeColor(value) {

    if (Number(value) > 0) return "positive";
    if (Number(value) < 0) return "negative";

    return "";
}

function showRankingEmpty(message) {

    const tbody = $("ranking-body");
    tbody.replaceChildren();

    const tr = document.createElement("tr");
    const td = document.createElement("td");

    td.colSpan = 11;
    td.className = "empty";
    td.textContent = message;

    tr.appendChild(td);
    tbody.appendChild(tr);
}

function renderRanking(rows) {

    const tbody = $("ranking-body");
    tbody.replaceChildren();

    if (rows.length === 0) {
        showRankingEmpty("ランキングデータがありません");
        return;
    }

    rows.forEach(row => {

        const tr = document.createElement("tr");

        addRankingCell(tr, row.No);
        addRankingCell(tr, row.Symbol);
        addRankingCell(tr, row.SymbolName);
        addRankingCell(tr, row.ExchangeName);

        addRankingCell(
            tr,
            formatNumber(row.CurrentPrice)
        );

        addRankingCell(
            tr,
            formatNumber(row.ChangeRatio),
            changeColor(row.ChangeRatio)
        );

        addRankingCell(
            tr,
            formatNumber(row.ChangePercentage),
            changeColor(row.ChangePercentage)
        );

        addRankingCell(
            tr,
            formatNumber(row.TradingVolume)
        );

        addRankingCell(
            tr,
            formatNumber(row.Turnover)
        );

        addRankingCell(
            tr,
            formatNumber(row.TickCount, 0)
        );

        addRankingCell(
            tr,
            formatNumber(
                row.RapidTradePercentage ??
                row.RapidPaymentPercentage
            )
        );

        tbody.appendChild(tr);
    });
}

async function loadRanking() {

    const button = $("ranking-button");
    const result = $("ranking-result");

    button.disabled = true;
    button.textContent = "取得中...";

    result.className = "connect-result loading";
    result.textContent = "ランキングを取得しています";

    $("ranking-count").textContent = "0";
    $("ranking-time").textContent = "--:--:--";

    showRankingEmpty("取得中...");

    try {

        const params = new URLSearchParams({
            type: $("ranking-type").value,
            exchange: $("ranking-exchange").value
        });

        const response = await fetch(
            "/api/ranking?" + params.toString(),
            { cache: "no-store" }
        );

        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(
                data.message || "ランキング取得失敗"
            );
        }

        renderRanking(data.ranking);

        $("ranking-count").textContent = data.count;

        $("ranking-time").textContent =
            new Date(data.fetched_at).toLocaleTimeString(
                "ja-JP",
                { timeZone: "Asia/Tokyo" }
            );

        result.className = "connect-result success";

        result.textContent = data.count > 0
            ? data.count + "件取得しました"
            : "取得成功：対象データ0件";

    } catch (error) {

        result.className = "connect-result error";
        result.textContent = error.message;

        showRankingEmpty("ランキング取得失敗");

    } finally {

        button.disabled = false;
        button.textContent = "ランキング取得";

        updateStatus();
    }
}

$("ranking-button").addEventListener("click", loadRanking);


/* Morning Scanner */

function showScanEmpty(message) {

    const tbody = $("scan-body");
    tbody.replaceChildren();

    const tr = document.createElement("tr");
    const td = document.createElement("td");

    td.colSpan = 7;
    td.className = "empty";
    td.textContent = message;

    tr.appendChild(td);
    tbody.appendChild(tr);
}


function renderScanStocks(stocks) {

    const tbody = $("scan-body");
    tbody.replaceChildren();

    if (!stocks.length) {
        showScanEmpty("対象銘柄がありません");
        return;
    }

    stocks.forEach((stock, index) => {

        const tr = document.createElement("tr");

        addRankingCell(tr, index + 1);
        addRankingCell(tr, stock.symbol);
        addRankingCell(tr, stock.name);
        addRankingCell(tr, stock.exchange);

        addRankingCell(
            tr,
            formatNumber(stock.current_price)
        );

        addRankingCell(
            tr,
            stock.appearance_count + " / 6",
            "accent"
        );

        const details = Object.entries(
            stock.rankings || {}
        ).map(([name, rank]) => {
            return name + ": " + (rank ?? "-") + "位";
        }).join(" / ");

        addRankingCell(tr, details);

        tbody.appendChild(tr);
    });
}


async function runMorningScan() {

    const button = $("scan-button");
    const result = $("scan-result");
    const summary = $("scan-summary");
    const rankingButton = $("ranking-button");
    const connectButton = $("connect-button");

    if (button.disabled) return;

    const rankingWasDisabled = rankingButton.disabled;
    const connectWasDisabled = connectButton.disabled;

    button.disabled = true;
    rankingButton.disabled = true;
    connectButton.disabled = true;

    button.textContent = "スキャン実行中...";

    result.className = "connect-result loading";
    result.textContent = "6種類のランキングを取得しています";

    summary.hidden = true;
    summary.textContent = "";

    showScanEmpty("スキャン実行中...");

    try {

        const response = await fetch("/api/scan", {
            method: "POST",
            cache: "no-store"
        });

        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(
                data.message || "スキャン失敗"
            );
        }

        renderScanStocks(data.stocks);

        const lines = Object.entries(
            data.ranking_counts
        ).map(([name, count]) => {
            return name + ": " + count + "件";
        });

        const total = Object.values(
            data.ranking_counts
        ).reduce((sum, count) => sum + count, 0);

        lines.push("-------------------------");
        lines.push("延べ取得件数: " + total + "件");
        lines.push(
            "重複除外後: " + data.stock_count + "銘柄"
        );
        lines.push("Scan ID: " + data.scan_id);
        lines.push("SQLite: 保存完了");

        summary.textContent = lines.join("\n");
        summary.hidden = false;

        result.className = "connect-result success";

        result.textContent = data.stock_count > 0
            ? "スキャン完了: " + data.stock_count + "銘柄"
            : "スキャン完了: 対象銘柄0件";

    } catch (error) {

        result.className = "connect-result error";
        result.textContent = error.message;

        showScanEmpty("スキャン失敗");

    } finally {

        button.disabled = false;
        rankingButton.disabled = rankingWasDisabled;
        connectButton.disabled = connectWasDisabled;

        button.textContent = "スキャン開始";

        updateStatus();
    }
}


$("scan-button").addEventListener(
    "click",
    runMorningScan
);



/* Stock Analysis */

let analysisRows = [];
let analysisRequestId = 0;

function analysisPercent(value) {

    if (value === null || value === undefined) {
        return "-";
    }

    return Number(value).toFixed(2) + "%";
}

function renderAnalysis() {

    const tbody = $("analysis-body");

    tbody.replaceChildren();

    const passedOnly =
        $("analysis-passed-only").checked;

    const rows = analysisRows
        .map((stock, index) => ({
            ...stock,
            rank: index + 1
        }))
        .filter(stock =>
            !passedOnly || stock.passed
        );

    if (!rows.length) {

        const tr = document.createElement("tr");
        const td = document.createElement("td");

        td.colSpan = 13;
        td.className = "empty";
        td.textContent = "対象銘柄がありません";

        tr.appendChild(td);
        tbody.appendChild(tr);

        return;
    }

    rows.forEach(stock => {

        const tr = document.createElement("tr");
        const m = stock.metrics;

        addRankingCell(tr, stock.rank);
        addRankingCell(tr, stock.symbol);
        addRankingCell(tr, stock.symbol_name);

        addRankingCell(
            tr,
            formatNumber(stock.current_price)
        );

        addRankingCell(
            tr,
            Number(stock.ranking_score).toFixed(2),
            "accent"
        );

        addRankingCell(
            tr,
            formatNumber(m.minimum_cost)
        );

        addRankingCell(
            tr,
            analysisPercent(m.previous_close_rate),
            changeColor(m.previous_close_rate)
        );

        addRankingCell(
            tr,
            analysisPercent(m.vwap_rate),
            changeColor(m.vwap_rate)
        );

        addRankingCell(
            tr,
            analysisPercent(m.spread_rate)
        );

        addRankingCell(
            tr,
            analysisPercent(m.range_rate)
        );

        addRankingCell(
            tr,
            stock.price_time || "-"
        );

        addRankingCell(
            tr,
            stock.passed ? "適合" : "除外",
            stock.passed ? "positive" : "negative"
        );

        addRankingCell(
            tr,
            stock.reasons.join(" / ") || "-"
        );

        tbody.appendChild(tr);

    });

}

async function loadAnalysis() {

    const requestId = ++analysisRequestId;

    const result = $("analysis-result");

    const params = new URLSearchParams({

        budget: $("analysis-budget").value,

        min_price: $("analysis-min-price").value,

        max_spread: $("analysis-spread").value,

        require_vwap: String(
            $("analysis-vwap").checked
        ),

        exclude_etf: String(
            $("analysis-etf").checked
        )

    });

    result.textContent = "分析中...";
    result.className = "connect-result loading";

    try {

        const response = await fetch(
            "/api/analysis?" + params.toString(),
            {cache: "no-store"}
        );

        const data = await response.json();

        if (requestId !== analysisRequestId) {
            return;
        }

        if (!response.ok || !data.success) {

            throw new Error(
                data.message || "分析失敗"
            );
        }

        analysisRows = data.stocks;

        $("analysis-total").textContent = data.total;
        $("analysis-passed").textContent = data.passed;
        $("analysis-excluded").textContent = data.excluded;

        result.className = "connect-result success";

        result.textContent =
            "Scan ID: " + (data.scan_id ?? "-") +
            " / 分析済み: " + data.total +
            " / 適合: " + data.passed;

        renderAnalysis();

    } catch (error) {

        if (requestId !== analysisRequestId) {
            return;
        }

        analysisRows = [];

        $("analysis-total").textContent = "-";
        $("analysis-passed").textContent = "-";
        $("analysis-excluded").textContent = "-";

        renderAnalysis();

        result.className = "connect-result error";
        result.textContent = error.message;

    }

}

$("analysis-button")
    .addEventListener("click", loadAnalysis);

document.querySelector('[data-page="analysis"]')
    .addEventListener("click", loadAnalysis);

[
    "analysis-budget",
    "analysis-min-price",
    "analysis-spread",
    "analysis-vwap",
    "analysis-etf"
].forEach(id => {

    $(id).addEventListener(
        "change", loadAnalysis
    );

});

$("analysis-passed-only")
    .addEventListener("change", renderAnalysis);

