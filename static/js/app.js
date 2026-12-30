const $ = id => document.getElementById(id);

let lastCandidateCount = null;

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
        $("candidate-count").textContent = lastCandidateCount ?? "-";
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

        lastCandidateCount = null;

        $("candidate-count").textContent = "-";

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



/* Candidate Selection */

let candidateRequestId = 0;


function candidateElement(tag, text, className) {

    const element = document.createElement(tag);

    if (text !== null && text !== undefined) {
        element.textContent = text;
    }

    if (className) {
        element.className = className;
    }

    return element;
}


function candidateNumber(value, digits = 2) {

    if (value === null || value === undefined) {
        return "-";
    }

    const number = Number(value);

    return Number.isFinite(number)
        ? number.toLocaleString("ja-JP", {
            maximumFractionDigits: digits
        })
        : "-";
}


function candidateMetric(parent, label, value) {

    const item = candidateElement(
        "div", null, "candidate-metric"
    );

    item.appendChild(
        candidateElement("small", label)
    );

    item.appendChild(
        candidateElement("strong", value)
    );

    parent.appendChild(item);
}


function candidateDetails(title, data) {

    const section = candidateElement(
        "div", null, "candidate-detail-section"
    );

    section.appendChild(
        candidateElement("h4", title)
    );

    const grid = candidateElement(
        "div", null, "candidate-metrics"
    );

    const fields = [
        ["終値", "close"],
        ["短期SMA", "sma_short"],
        ["中期SMA", "sma_medium"],
        ["長期SMA", "sma_long"],
        ["RSI", "rsi"],
        ["MACD", "macd"],
        ["MACD Signal", "macd_signal"],
        ["MACD Histogram", "macd_histogram"],
        ["ATR", "atr"],
        ["ATR率 (%)", "atr_rate"],
        ["出来高倍率", "volume_ratio"],
        ["BB位置", "bb_position"],
        ["直近騰落率 (%)", "return_1"],
        ["5本騰落率 (%)", "return_5"],
        ["分析本数", "candle_count"]
    ];

    fields.forEach(([label, key]) => {

        candidateMetric(
            grid,
            label,
            candidateNumber(data[key], 4)
        );

    });

    const trend = data.bullish_alignment
        ? "上昇配列"
        : data.bearish_alignment
            ? "下降配列"
            : "混合配列";

    candidateMetric(grid, "移動平均線", trend);

    section.appendChild(grid);

    section.appendChild(
        candidateElement(
            "small",
            "最新足: " + (data.candle_time || "-")
        )
    );

    return section;
}


function createCandidateCard(stock) {

    const card = candidateElement(
        "article", null, "candidate-card"
    );

    const header = candidateElement(
        "div", null, "candidate-header"
    );

    header.appendChild(
        candidateElement(
            "div",
            "#" + stock.rank,
            "candidate-rank"
        )
    );

    const identity = candidateElement(
        "div", null, "candidate-identity"
    );

    identity.appendChild(
        candidateElement("h3", stock.name)
    );

    identity.appendChild(
        candidateElement("small", stock.symbol)
    );

    header.appendChild(identity);

    header.appendChild(
        candidateElement(
            "div",
            Number(stock.total_score).toFixed(2),
            "candidate-total-score"
        )
    );

    card.appendChild(header);

    const bar = candidateElement(
        "div", null, "candidate-score-bar"
    );

    const segments = [
        [stock.ranking_score * 0.30, "ranking"],
        [stock.daily_score * 0.30, "daily"],
        [stock.intraday_score * 0.40, "intraday"]
    ];

    segments.forEach(([score, kind]) => {

        const segment = candidateElement(
            "div", null, "segment-" + kind
        );

        segment.style.width =
            Math.max(0, Math.min(100, score)) + "%";

        bar.appendChild(segment);

    });

    card.appendChild(bar);

    const metrics = candidateElement(
        "div", null, "candidate-metrics"
    );

    candidateMetric(
        metrics,
        "株価",
        candidateNumber(stock.current_price) + " 円"
    );

    candidateMetric(
        metrics,
        "最低購入金額",
        candidateNumber(stock.minimum_cost) + " 円"
    );

    candidateMetric(
        metrics,
        "ランキング",
        candidateNumber(stock.ranking_score) + " / 100"
    );

    candidateMetric(
        metrics,
        "日足",
        candidateNumber(stock.daily_score) + " / 100"
    );

    candidateMetric(
        metrics,
        "5分足",
        candidateNumber(stock.intraday_score) + " / 100"
    );

    card.appendChild(metrics);

    card.appendChild(
        candidateElement(
            "small",
            "株価時刻: " + (stock.price_time || "-"),
            "candidate-time"
        )
    );

    const details = candidateElement(
        "details", null, "candidate-details"
    );

    details.appendChild(
        candidateElement(
            "summary",
            "テクニカル分析の詳細"
        )
    );

    details.appendChild(
        candidateDetails("日足分析", stock.daily)
    );

    details.appendChild(
        candidateDetails("5分足分析", stock.intraday)
    );

    card.appendChild(details);

    return card;
}


function renderCandidates(data) {

    const list = $("candidate-list");

    list.replaceChildren();

    const stocks = data.candidates || [];

    $("candidate-scored").textContent =
        data.scored_count;

    $("candidate-total").textContent =
        stocks.length;

    $("candidate-best").textContent =
        stocks.length
            ? Number(stocks[0].total_score).toFixed(2)
            : "-";

    $("candidate-average").textContent =
        stocks.length
            ? (
                stocks.reduce(
                    (sum, stock) => sum + stock.total_score,
                    0
                ) / stocks.length
              ).toFixed(2)
            : "-";

    if (!stocks.length) {

        list.appendChild(
            candidateElement(
                "p",
                "条件を満たす購入候補がありません",
                "empty"
            )
        );

    } else {

        stocks.forEach(stock => {

            list.appendChild(
                createCandidateCard(stock)
            );

        });

    }

    const tbody = $("candidate-excluded");

    tbody.replaceChildren();

    const excluded = data.excluded || [];

    if (!excluded.length) {

        const tr = document.createElement("tr");

        const td = candidateElement(
            "td", "除外銘柄なし", "empty"
        );

        td.colSpan = 3;

        tr.appendChild(td);
        tbody.appendChild(tr);

    } else {

        excluded.forEach(stock => {

            const tr = document.createElement("tr");

            addRankingCell(tr, stock.symbol);
            addRankingCell(tr, stock.name);

            addRankingCell(
                tr,
                (stock.reasons || []).join(" / ")
            );

            tbody.appendChild(tr);

        });

    }

}


async function loadCandidates() {

    const requestId = ++candidateRequestId;

    const result = $("candidate-result");
    const button = $("candidate-button");

    const params = new URLSearchParams({
        budget: $("candidate-budget").value,
        min_score: $("candidate-score").value,
        limit: $("candidate-limit").value
    });

    button.disabled = true;

    result.className = "connect-result loading";
    result.textContent = "購入候補を評価しています...";

    try {

        const response = await fetch(
            "/api/candidates?" + params.toString(),
            {cache: "no-store"}
        );

        const data = await response.json();

        if (requestId !== candidateRequestId) {
            return;
        }

        if (!response.ok || !data.success) {

            throw new Error(
                data.message || "候補取得失敗"
            );

        }

        renderCandidates(data);

        lastCandidateCount = data.candidate_count;

        $("candidate-count").textContent =
            lastCandidateCount;

        result.className = "connect-result success";

        result.textContent =
            "Scan ID: " + (data.scan_id ?? "-") +
            " / 評価済み: " + data.scored_count +
            " / 購入候補: " + data.candidate_count +
            " / 保存データ評価";

    } catch (error) {

        if (requestId !== candidateRequestId) {
            return;
        }

        renderCandidates({
            scored_count: 0,
            candidates: [],
            excluded: []
        });

        result.className = "connect-result error";
        result.textContent = error.message;

        lastCandidateCount = null;
        $("candidate-count").textContent = "-";

        $("candidate-list").textContent =
            "購入候補を取得できませんでした";

    } finally {

        if (requestId === candidateRequestId) {
            button.disabled = false;
        }

    }

}


$("candidate-button")
    .addEventListener("click", loadCandidates);

document.querySelector('[data-page="candidates"]')
    .addEventListener("click", loadCandidates);

[
    "candidate-budget",
    "candidate-score",
    "candidate-limit"
].forEach(id => {

    $(id).addEventListener(
        "change", loadCandidates
    );

});




/* Morning Pipeline Manager */

let pipelinePolling = false;
let pipelineSubmitting = false;

const pipelineStages = {
    LIVE: [
        ["START", "実行開始"],
        ["RANKING", "ランキング取得"],
        ["SCREENING", "一次スクリーニング"],
        ["COLLECTION", "個別情報取得"],
        ["VALIDATION", "データ品質確認"],
        ["HISTORY", "時系列データ取得"],
        ["SELECTION", "テクニカル分析・候補選定"],
        ["SAVE", "SQLite保存"],
        ["FINISH", "完了"]
    ],
    REVIEW: [
        ["START", "実行開始"],
        ["VALIDATION", "保存データ確認"],
        ["SCREENING", "一次スクリーニング"],
        ["COLLECTION_CHECK", "個別情報照合"],
        ["FILTERING", "二次スクリーニング"],
        ["SELECTION", "テクニカル分析・候補選定"],
        ["SAVE", "SQLite保存"],
        ["FINISH", "完了"]
    ]
};


function renderPipelineStages(stage, status, mode) {

    const container = $("pipeline-stage-list");

    container.replaceChildren();

    const stages = pipelineStages[mode] ||
                   pipelineStages.REVIEW;

    const current = stages.findIndex(
        item => item[0] === stage
    );

    const percent = status === "SUCCESS"
        ? 100
        : Math.max(0, current) /
          stages.length * 100;

    $("pipeline-progress-bar").style.width =
        percent + "%";

    stages.forEach(([key, label], index) => {

        let state = "pending";
        let symbol = "○";

        if (status === "SUCCESS" || index < current) {

            state = "completed";
            symbol = "✓";

        } else if (index === current) {

            if (status === "FAILED") {

                state = "failed";
                symbol = "×";

            } else {

                state = "active";
                symbol = "●";

            }

        }

        const row = candidateElement(
            "div", null, "pipeline-stage " + state
        );

        row.appendChild(
            candidateElement(
                "span", symbol, "pipeline-stage-icon"
            )
        );

        row.appendChild(
            candidateElement("span", label)
        );

        container.appendChild(row);

    });

}


function renderPipeline(data) {

    const worker = data.worker;
    const latest = data.latest;

    const busy = worker.running ||
                 pipelineSubmitting;

    $("pipeline-review-button").disabled = busy;

    $("pipeline-live-button").disabled =
        busy || !data.live_enabled;

    const activeRun = latest &&
        worker.started_at &&
        Date.parse(latest.started_at) >=
        Date.parse(worker.started_at);

    const record = worker.running && !activeRun
        ? null
        : latest;

    const mode = worker.running
        ? worker.mode
        : record?.result?.execution_mode ||
          (activeRun ? worker.mode : null) ||
          "-";

    $("pipeline-mode").textContent = mode;

    const status = worker.running
        ? "RUNNING"
        : worker.error
            ? "FAILED"
            : record?.status === "RUNNING"
                ? "UNKNOWN"
                : record?.status || "未実行";

    $("pipeline-status").textContent = status;

    $("pipeline-status").className =
        "value " +
        (status === "SUCCESS" ? "success" : "");

    const stage = record?.stage ||
                  (worker.running ? "START" : null);

    renderPipelineStages(stage, status, mode);

    const fields = {
        "pipeline-id": "id",
        "pipeline-scan-id": "scan_id",
        "pipeline-started": "started_at",
        "pipeline-finished": "finished_at",
        "pipeline-ranking-count": "ranking_count",
        "pipeline-screened-count": "screened_count",
        "pipeline-collected-count": "collected_count",
        "pipeline-filtered-count": "filtered_count",
        "pipeline-history-count": "history_count"
    };

    Object.entries(fields).forEach(([id, key]) => {

        $(id).textContent = record?.[key] ?? "-";

    });

    const successful =
        !worker.running &&
        !worker.error &&
        record?.status === "SUCCESS";

    $("pipeline-candidates").textContent =
        successful ? record.candidate_count : "-";

    $("pipeline-error").textContent =
        worker.error ||
        record?.error ||
        (status === "UNKNOWN"
            ? "実行終了状態を確認できません"
            : "");

    $("pipeline-message").textContent =
        worker.running
            ? "パイプライン実行中..."
            : worker.error
                ? "パイプライン実行失敗"
                : "最新実行記録を表示しています";

    const tbody = $("pipeline-candidate-body");

    tbody.replaceChildren();

    const candidates = successful
        ? record.result?.candidates || []
        : [];

    candidates.forEach(stock => {

        const tr = document.createElement("tr");

        [
            stock.rank,
            stock.symbol,
            stock.name,
            candidateNumber(stock.current_price),
            candidateNumber(stock.minimum_cost),
            candidateNumber(stock.total_score)
        ].forEach(value => {

            addRankingCell(tr, value);

        });

        tbody.appendChild(tr);

    });

    if (!candidates.length) {

        const tr = document.createElement("tr");

        const td = candidateElement(
            "td",
            "表示できる購入候補はありません",
            "empty"
        );

        td.colSpan = 6;

        tr.appendChild(td);
        tbody.appendChild(tr);

    }

}


async function refreshPipeline() {

    if (pipelinePolling) {
        return;
    }

    pipelinePolling = true;

    try {

        const response = await fetch(
            "/api/pipeline/status",
            {cache: "no-store"}
        );

        const data = await response.json();

        if (!response.ok || !data.success) {

            throw new Error("状態取得失敗");

        }

        renderPipeline(data);

    } catch (error) {

        $("pipeline-message").textContent =
            "状態取得失敗: " + error.message;

        $("pipeline-review-button").disabled = true;
        $("pipeline-live-button").disabled = true;

    } finally {

        pipelinePolling = false;

    }

}


async function refreshMarketStatus() {

    try {

        const response = await fetch(
            "/api/market/status",
            {cache: "no-store"}
        );

        const data = await response.json();

        if (!response.ok || !data.success) {

            throw new Error("Market status unavailable");

        }

        $("pipeline-market").textContent =
            !data.trading_day
                ? "休場日"
                : data.morning_window
                    ? "実行時間内"
                    : "時間外";

    } catch (error) {

        $("pipeline-market").textContent = "取得失敗";

    }

}


async function startPipeline(mode) {

    if (pipelineSubmitting) {
        return;
    }

    pipelineSubmitting = true;

    $("pipeline-review-button").disabled = true;
    $("pipeline-live-button").disabled = true;

    $("pipeline-message").textContent =
        "実行要求を送信しています...";

    try {

        const response = await fetch(
            "/api/pipeline/start",
            {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({mode})
            }
        );

        const data = await response.json();

        if (!response.ok || !data.success) {

            throw new Error(
                data.message || "実行開始失敗"
            );

        }

    } catch (error) {

        $("pipeline-message").textContent =
            error.message;

        window.alert(error.message);

    } finally {

        pipelineSubmitting = false;

        await refreshPipeline();

    }

}


$("pipeline-review-button")
    .addEventListener("click", () => {

        startPipeline("REVIEW");

    });


$("pipeline-live-button")
    .addEventListener("click", () => {

        if (window.confirm(
            "新規市場データを取得しますか？"
        )) {

            startPipeline("LIVE");

        }

    });


document.querySelector('[data-page="logs"]')
    .addEventListener("click", () => {

        refreshPipeline();
        refreshMarketStatus();

    });


setInterval(() => {

    if ($("logs").classList.contains("active")) {

        refreshPipeline();

    }

}, 2000);


setInterval(() => {

    if ($("logs").classList.contains("active")) {

        refreshMarketStatus();

    }

}, 30000);


/* AI analysis */

let aiPolling = false;
let aiSubmitting = false;

function aiElement(tag, text, className) {

    const element = document.createElement(tag);

    if (text !== undefined && text !== null) {
        element.textContent = String(text);
    }

    if (className) {
        element.className = className;
    }

    return element;
}

function aiSet(id, value) {

    document.getElementById(id).textContent =
        value ?? "-";
}

function aiMoney(value) {

    if (!Number.isFinite(value)) {
        return "-";
    }

    return value.toLocaleString("ja-JP") + "円";
}

function createAIDecisionCard(stock) {

    const decision = stock.decision.toLowerCase();

    const card = aiElement(
        "div", null,
        "ai-decision-card " + decision
    );

    const header = aiElement(
        "div", null, "ai-decision-header"
    );

    header.append(
        aiElement(
            "div",
            stock.symbol + " " + stock.name,
            "ai-decision-name"
        ),
        aiElement(
            "span",
            stock.decision,
            "ai-verdict " + decision
        )
    );

    card.append(header);

    card.append(
        aiElement("p", "株価：" + aiMoney(stock.price)),
        aiElement(
            "p",
            "最低購入金額：" + aiMoney(stock.minimum_cost)
        ),
        aiElement(
            "p",
            "総合スコア：" + stock.total_score
        ),
        aiElement(
            "p",
            "AI自己評価：" + stock.confidence + " / 100"
        )
    );

    const track = aiElement(
        "div", null, "ai-confidence-track"
    );

    const fill = aiElement(
        "div", null, "ai-confidence-fill"
    );

    fill.style.width = Math.max(
        0, Math.min(100, stock.confidence)
    ) + "%";

    track.append(fill);
    card.append(track);

    card.append(
        aiElement("strong", "判断根拠")
    );

    const reasons = aiElement(
        "ul", null, "ai-reasons"
    );

    for (const reason of stock.reasons) {

        reasons.append(
            aiElement("li", reason)
        );
    }

    card.append(reasons);

    card.append(
        aiElement(
            "div",
            "リスク管理：未評価 / 注文なし",
            "ai-risk-note"
        )
    );

    return card;
}

function renderAIStatus(data) {

    const worker = data.worker || {};
    const latest = data.latest;

    const button = document.getElementById("ai-start");
    const loading = document.getElementById("ai-loading");
    const list = document.getElementById("ai-decisions");

    const sourceReady =
        data.latest_pipeline_status === "SUCCESS";

    button.disabled =
        Boolean(worker.running) ||
        aiSubmitting ||
        !sourceReady;

    loading.hidden = !worker.running;

    aiSet("ai-source-warning", "");

    for (const id of [
        "ai-buy-count",
        "ai-wait-count",
        "ai-skip-count",
        "ai-elapsed",
        "ai-model",
        "ai-run-id",
        "ai-pipeline-id",
        "ai-finished",
        "ai-input-tokens",
        "ai-output-tokens"
    ]) {
        aiSet(id, "-");
    }

    list.replaceChildren();

    if (worker.running) {

        aiSet("ai-message", "AI分析実行中...");

        list.append(
            aiElement("p", "新しい分析結果を待っています")
        );

        return;
    }

    if (worker.error) {

        aiSet(
            "ai-message",
            "AI分析失敗：" + worker.error
        );

        return;
    }

    if (!latest) {

        aiSet("ai-message", "AI分析未実行");
        return;
    }

    aiSet("ai-model", latest.model);
    aiSet("ai-run-id", latest.id);
    aiSet("ai-pipeline-id", latest.pipeline_id);
    aiSet("ai-finished", latest.finished_at);

    if (latest.status === "RUNNING") {

        aiSet(
            "ai-message",
            "実行記録あり：外部実行中または中断の可能性"
        );

        return;
    }

    if (latest.status !== "SUCCESS") {

        aiSet(
            "ai-message",
            "分析失敗：" + (latest.error || "Unknown error")
        );

        return;
    }

    const result = latest.result;

    if (!result) {

        aiSet("ai-message", "分析結果がありません");
        return;
    }

    aiSet(
        "ai-message",
        "分析完了：過去データ分析結果"
    );

    if (
        latest.pipeline_id !== data.latest_pipeline_id ||
        !sourceReady
    ) {

        aiSet(
            "ai-source-warning",
            "最新パイプラインと一致しない過去の分析結果です。"
        );
    }

    aiSet("ai-buy-count", result.buy_count);
    aiSet("ai-wait-count", result.wait_count);
    aiSet("ai-skip-count", result.skip_count);

    aiSet(
        "ai-elapsed",
        Number(result.elapsed_seconds).toFixed(1) + "秒"
    );

    aiSet("ai-input-tokens", result.input_tokens);
    aiSet("ai-output-tokens", result.output_tokens);

    for (const stock of result.decisions) {

        list.append(
            createAIDecisionCard(stock)
        );
    }

    if (result.decisions.length === 0) {

        list.append(
            aiElement("p", "分析対象銘柄なし")
        );
    }
}

async function refreshAIStatus() {

    if (aiPolling) return;

    aiPolling = true;

    try {

        const response = await fetch(
            "/api/ai/status",
            {cache: "no-store"}
        );

        const data = await response.json();

        if (!response.ok || !data.success) {

            throw new Error(
                data.message || "Status request failed"
            );
        }

        renderAIStatus(data);

    } catch (error) {

        aiSet(
            "ai-message",
            "状態取得失敗：" + error.message
        );

        document.getElementById("ai-start").disabled = true;

    } finally {

        aiPolling = false;
    }
}

async function startAIAnalysis() {

    if (aiSubmitting) return;

    if (!window.confirm(
        "保存済み購入候補のAI分析を開始しますか？"
    )) return;

    aiSubmitting = true;

    document.getElementById("ai-start").disabled = true;

    aiSet("ai-message", "AI分析開始要求中...");

    try {

        const response = await fetch(
            "/api/ai/start",
            {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({})
            }
        );

        const data = await response.json();

        if (!response.ok || !data.success) {

            throw new Error(
                data.message || "AI start failed"
            );
        }

        aiSet("ai-message", "AI分析実行中...");

    } catch (error) {

        aiSet(
            "ai-message",
            "開始失敗：" + error.message
        );

    } finally {

        aiSubmitting = false;
    }
}

document.getElementById("ai-start")
    .addEventListener("click", startAIAnalysis);

document.querySelector('[data-page="ai"]')
    .addEventListener("click", refreshAIStatus);

setInterval(() => {

    if (
        document.getElementById("ai")
            .classList.contains("active")
    ) {
        refreshAIStatus();
    }

}, 3000);


/* Risk management dashboard */

let riskLoading = false;

function riskElement(tag, value, className) {

    const element = document.createElement(tag);

    if (value !== undefined && value !== null) {
        element.textContent = String(value);
    }

    if (className) {
        element.className = className;
    }

    return element;
}

function riskSet(id, value) {
    document.getElementById(id).textContent = value;
}

function riskNumber(value, digits = 0) {

    if (
        typeof value !== "number" ||
        !Number.isFinite(value)
    ) {
        return "--";
    }

    return value.toLocaleString("ja-JP", {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits
    });
}

function riskMoney(value, digits = 0) {

    const formatted = riskNumber(value, digits);

    return formatted === "--"
        ? formatted
        : formatted + "円";
}

function riskDetail(label, value) {

    const row = riskElement(
        "div", null, "risk-detail-row"
    );

    row.append(
        riskElement("span", label),
        riskElement("strong", value)
    );

    return row;
}

function createRiskCard(item) {

    const card = riskElement(
        "div", null, "risk-stock-card"
    );

    const header = riskElement(
        "div", null, "risk-toolbar"
    );

    const approved = item.status === "APPROVED";

    header.append(
        riskElement(
            "div",
            item.symbol + " " + item.name,
            "risk-stock-title"
        ),
        riskElement(
            "span",
            item.status,
            "risk-badge " + (
                approved
                    ? "risk-approved"
                    : "risk-rejected"
            )
        )
    );

    card.append(header);

    if (approved) {

        const details = [
            ["購入数量",
                riskNumber(item.quantity) + "株"],
            ["購入価格",
                riskMoney(item.entry_price, 2)],
            ["購入金額",
                riskMoney(item.investment)],
            ["損切り価格",
                riskMoney(item.stop_price, 2)],
            ["利確価格",
                riskMoney(item.target_price, 2)],
            ["ATR",
                riskNumber(item.atr, 4)],
            ["想定損失",
                riskMoney(item.estimated_loss, 2)],
            ["想定利益",
                riskMoney(item.estimated_profit, 2)],
            ["リスクリワード",
                "1 : " + riskNumber(
                    item.risk_reward_ratio, 2
                )],
            ["AI判断信頼度",
                riskNumber(item.confidence) + "%"]
        ];

        for (const [label, value] of details) {
            card.append(riskDetail(label, value));
        }
    }

    if (item.market) {

        card.append(
            riskDetail(
                "最良買気配",
                riskMoney(item.market.bid, 2)
            ),
            riskDetail(
                "最良売気配",
                riskMoney(item.market.ask, 2)
            ),
            riskDetail(
                "スプレッド",
                riskNumber(
                    item.market.spread_ratio * 100,
                    4
                ) + "%"
            ),
            riskDetail(
                "評価日時",
                item.market.checked_at || "--"
            )
        );
    }

    const reasons = riskElement(
        "div", null, "risk-reasons"
    );

    for (const reason of item.reasons || []) {
        reasons.append(
            riskElement("div", reason)
        );
    }

    card.append(reasons);

    card.append(
        riskDetail(
            "注文許可",
            item.order_allowed === false
                ? "禁止"
                : "異常：確認が必要"
        )
    );

    return card;
}

function clearRiskResult() {

    for (const id of [
        "risk-capital",
        "risk-investment",
        "risk-cash",
        "risk-loss",
        "risk-approved",
        "risk-rejected",
        "risk-usage"
    ]) {
        riskSet(id, "--");
    }

    riskSet("risk-source", "");

    document.getElementById(
        "risk-bar-fill"
    ).style.width = "0%";

    document.getElementById(
        "risk-items"
    ).replaceChildren();
}

function renderRiskResult(data) {

    clearRiskResult();

    const run = data.risk_run;

    if (!run) {

        riskSet(
            "risk-message",
            "リスク評価結果がありません。"
        );

        return;
    }

    riskSet(
        "risk-source",
        `Risk #${run.id} / AI #${run.ai_run_id}` +
        ` / Pipeline #${run.pipeline_id}` +
        ` / ${run.finished_at || run.started_at}`
    );

    if (
        run.status !== "SUCCESS" ||
        !run.result
    ) {

        riskSet(
            "risk-message",
            `実行状態：${run.status}` +
            (run.error ? ` / ${run.error}` : "")
        );

        return;
    }

    const result = run.result;

    const stale = (
        run.ai_run_id !== data.latest_ai_run_id ||
        run.pipeline_id !== data.latest_pipeline_id ||
        data.latest_ai_status !== "SUCCESS" ||
        data.latest_pipeline_status !== "SUCCESS"
    );

    let message = run.mode === "REVIEW"
        ? "REVIEW：過去データによる評価です。"
        : "MARKET：取得時点の市場データによる評価です。";

    if (stale) {
        message += " 最新のAI・市場分析結果とは一致しません。";
    }

    message += " 現在の注文許可を示すものではありません。";

    riskSet("risk-message", message);

    riskSet(
        "risk-capital",
        riskMoney(result.initial_capital)
    );

    riskSet(
        "risk-investment",
        riskMoney(result.total_investment)
    );

    riskSet(
        "risk-cash",
        riskMoney(result.remaining_cash)
    );

    riskSet(
        "risk-loss",
        riskMoney(result.total_estimated_risk, 2)
    );

    riskSet(
        "risk-approved",
        riskNumber(result.approved_count)
    );

    riskSet(
        "risk-rejected",
        riskNumber(result.rejected_count)
    );

    const usage = result.initial_capital > 0
        ? result.total_investment /
          result.initial_capital * 100
        : 0;

    riskSet(
        "risk-usage",
        riskNumber(usage, 2) + "%"
    );

    document.getElementById(
        "risk-bar-fill"
    ).style.width = (
        Math.min(100, Math.max(0, usage)) + "%"
    );

    const container = document.getElementById(
        "risk-items"
    );

    for (const item of result.items || []) {
        container.append(createRiskCard(item));
    }

    if (!result.items || !result.items.length) {

        container.append(
            riskElement(
                "div",
                "評価対象となるBUY銘柄はありません。",
                "risk-panel"
            )
        );
    }
}

function renderRiskSettings(settings) {

    const container = document.getElementById(
        "risk-settings"
    );

    container.replaceChildren();

    const rows = [
        ["初期運用資金",
            riskMoney(settings.INITIAL_CAPITAL)],
        ["1銘柄の投資上限",
            riskNumber(
                settings.MAX_POSITION_RATIO * 100, 1
            ) + "%"],
        ["全体の投資上限",
            riskNumber(
                settings.MAX_EXPOSURE_RATIO * 100, 1
            ) + "%"],
        ["1取引の許容損失",
            riskNumber(
                settings.MAX_TRADE_RISK_RATIO * 100, 1
            ) + "%"],
        ["1日の許容損失",
            riskNumber(
                settings.MAX_DAILY_RISK_RATIO * 100, 1
            ) + "%"],
        ["最大保有数",
            riskNumber(settings.MAX_POSITIONS) + "銘柄"],
        ["ATR倍率",
            riskNumber(settings.ATR_MULTIPLIER, 1)],
        ["リスクリワード",
            "1 : " + riskNumber(
                settings.RISK_REWARD_RATIO, 1
            )],
        ["最低AI信頼度",
            riskNumber(settings.MIN_AI_CONFIDENCE) + "%"],
        ["最大スプレッド",
            riskNumber(
                settings.MAX_SPREAD_RATIO * 100, 2
            ) + "%"],
        ["最大価格変動",
            riskNumber(
                settings.MAX_PRICE_CHANGE_RATIO * 100, 2
            ) + "%"],
        ["最大株価経過時間",
            riskNumber(
                settings.MAX_QUOTE_AGE_SECONDS
            ) + "秒"]
    ];

    for (const [label, value] of rows) {

        const panel = riskElement(
            "div", null, "risk-panel"
        );

        panel.append(
            riskDetail(label, value)
        );

        container.append(panel);
    }
}

function renderRiskHistory(runs) {

    const body = document.getElementById(
        "risk-history"
    );

    body.replaceChildren();

    for (const run of runs) {

        const row = document.createElement("tr");

        const values = [
            run.id,
            run.ai_run_id,
            run.mode,
            run.finished_at || run.started_at,
            run.status,
            run.approved_count,
            run.rejected_count,
            riskMoney(run.total_investment),
            riskMoney(run.total_estimated_risk, 2)
        ];

        for (const value of values) {
            row.append(riskElement("td", value));
        }

        body.append(row);
    }
}

async function riskFetch(url) {

    const response = await fetch(url, {
        cache: "no-store"
    });

    if (!response.ok) {
        throw new Error(
            "HTTP " + response.status
        );
    }

    const data = await response.json();

    if (!data.success) {
        throw new Error(
            data.message || "取得失敗"
        );
    }

    return data;
}

async function refreshRiskDashboard() {

    if (riskLoading) return;

    riskLoading = true;

    const button = document.getElementById(
        "risk-refresh"
    );

    button.disabled = true;

    try {

        const [latest, settings, history] =
            await Promise.all([
                riskFetch("/api/risk/latest"),
                riskFetch("/api/risk/settings"),
                riskFetch("/api/risk/history")
            ]);

        renderRiskResult(latest);

        renderRiskSettings(settings.settings);

        renderRiskHistory(history.runs);

    } catch (error) {

        clearRiskResult();

        document.getElementById(
            "risk-settings"
        ).replaceChildren();

        document.getElementById(
            "risk-history"
        ).replaceChildren();

        riskSet(
            "risk-message",
            "取得失敗：" + error.message
        );

    } finally {

        riskLoading = false;

        button.disabled = false;
    }
}

document.querySelector('[data-page="risk"]')
    .addEventListener(
        "click",
        refreshRiskDashboard
    );

document.getElementById("risk-refresh")
    .addEventListener(
        "click",
        refreshRiskDashboard
    );

setInterval(() => {

    if (
        document.getElementById("risk")
            .classList.contains("active")
    ) {
        refreshRiskDashboard();
    }

}, 5000);

