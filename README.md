# Hyperliquid Spot Swap

Spot token swaps on Hyperliquid using the official Python SDK. This repository documents our findings and provides working code for spot trading on Hypercore.

## Table of Contents

- [Why Use the SDK](#why-use-the-sdk)
- [Installation](#installation)
- [Quick Start](#quick-start)
- [Key Discoveries](#key-discoveries)
- [CLI Usage](#cli-usage)
- [Python API](#python-api)
- [Technical Deep Dive](#technical-deep-dive)
- [Troubleshooting](#troubleshooting)
- [API Reference](#api-reference)

---

## Why Use the SDK

**TL;DR**: Don't try to build API signatures manually. Use the official SDK.

Hyperliquid uses **EIP-712 typed data signatures** which are complex to implement correctly. The signing process involves:

```
1. Build the action payload with exact schema
2. Create EIP-712 domain separator (chain ID, verifying contract, etc.)
3. Hash the structured data according to EIP-712 spec
4. Sign with eth_signTypedData equivalent
5. Add nonce, timestamp, vault address
6. Format signature as r + s + v
7. POST to /exchange endpoint
```

Common failure points when building manually:

| Issue | Description |
|-------|-------------|
| Wrong domain | Hyperliquid has specific EIP-712 domain parameters |
| Nonce handling | Must be unique and incrementing per action |
| Action structure | Order payload must match exact schema |
| Timestamp | Must be within acceptable server range |
| Signature format | Must be `r + s + v` in correct byte order |

**The SDK handles all of this automatically.** Just install it:

```bash
pip install hyperliquid-python-sdk
```

---

## Installation

```bash
# Clone repository
git clone https://github.com/yourusername/zoomer-swapstest.git
cd zoomer-swapstest

# Create virtual environment (recommended)
python -m venv venv

# Activate (Windows)
venv\Scripts\activate

# Activate (Linux/Mac)
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### Dependencies

```
hyperliquid-python-sdk>=0.8.0
eth-account>=0.10.0
python-dotenv>=1.0.0
rich>=13.7.0
```

---

## Quick Start

### 1. Set your private key

```bash
# Windows PowerShell
$env:PRIVATE_KEY="your_private_key_here"

# Windows CMD
set PRIVATE_KEY=your_private_key_here

# Linux/Mac
export PRIVATE_KEY=your_private_key_here
```

Or create a `.env` file:

```env
PRIVATE_KEY=your_private_key_here
NETWORK=mainnet
SLIPPAGE=0.05
```

### 2. Check your balances

```bash
python main.py balances
```

### 3. Make a swap

```bash
# Buy $10+ of USOL (wrapped SOL)
python main.py spend USOL 12 --yes
```

---

## Key Discoveries

These are the critical findings from implementing and testing spot swaps on Hyperliquid:

### 1. No `spot_order()` Method

The SDK documentation may reference `exchange.spot_order()`, but **this method doesn't exist** in the current SDK version. Instead, use the generic `exchange.order()` method with the correct pair name:

```python
# WRONG - doesn't exist
exchange.spot_order(name="USOL", ...)

# CORRECT - use generic order() with pair name
exchange.order(name="@156", ...)  # @156 is USOL/USDC pair
```

### 2. Spot Pair Naming Convention

Spot pairs use the `@index` format, not token names:

| Token | Pair Name | How to Find |
|-------|-----------|-------------|
| PURR | `PURR/USDC` | Canonical pairs use readable names |
| USOL | `@156` | Non-canonical use `@` + pair index |
| HYPE | `@150` | Look up in `spot_meta()` universe |

**Finding the pair name programmatically:**

```python
meta = info.spot_meta()

# Find token index
token_index = next(t['index'] for t in meta['tokens'] if t['name'] == 'USOL')

# Find pair in universe
pair = next(p for p in meta['universe'] 
            if p['tokens'] == [token_index, 0])  # 0 = USDC

pair_name = pair['name']  # e.g., '@156'
```

### 3. Minimum Order Value: $10 USDC

Most spot pairs require a **minimum order value of $10 USDC**. Orders below this will fail:

```python
# This will FAIL
result = exchange.order(name='@156', sz=0.037, ...)  # ~$4.70

# Error: "Order must have minimum value of 10 USDC. asset=10156"
```

**Solution**: Always ensure order value exceeds $10:

```python
price = 127.0  # USOL price
min_size = 10.0 / price  # ~0.079
size = max(requested_size, min_size * 1.05)  # Add 5% buffer
```

### 4. Price Tick Size: 2 Decimals

Prices must be rounded to **2 decimal places** (tick size):

```python
# WRONG
limit_price = 133.2395  # Too many decimals

# Error: "Price must be divisible by tick size. asset=10156"

# CORRECT
limit_price = round(price * 1.05, 2)  # 133.24
```

### 5. Size Decimals Vary by Token

Each token has different size precision. Check `szDecimals` in token metadata:

| Token | szDecimals | Example |
|-------|------------|---------|
| USOL | 3 | 0.079 |
| HYPE | 0 | 10 (whole numbers only) |
| PURR | 0 | 100 |

```python
meta = info.spot_meta()
token = next(t for t in meta['tokens'] if t['name'] == 'USOL')
decimals = token['szDecimals']  # 3

size = round(raw_size, decimals)
```

### 6. Wrapped Token Price Lookups

Some spot tokens are wrapped versions with different names in price feeds:

| Spot Token | Price Feed Key |
|------------|----------------|
| USOL | SOL |
| UBTC | BTC |
| UETH | ETH |
| UBONK | BONK |
| UDOGE | DOGE |

```python
# Price lookup mapping
PRICE_KEY_MAP = {
    "USOL": "SOL",
    "UBTC": "BTC",
    "UETH": "ETH",
}

mids = info.all_mids()
price_key = PRICE_KEY_MAP.get(token_name, token_name)
price = float(mids[price_key])
```

### 7. Separate Spot and Perps Balances

USDC exists in **two separate accounts**:
- **Perps account**: For perpetual trading margin
- **Spot account**: For spot trading

Transfer between them:

```python
# Transfer $100 from perps to spot
exchange.usd_class_transfer(amount=100.0, to_perp=False)

# Transfer $100 from spot to perps
exchange.usd_class_transfer(amount=100.0, to_perp=True)
```

### 8. Order Types for Market Orders

Hyperliquid doesn't have true "market" orders. Use IOC (Immediate-or-Cancel) with aggressive pricing:

```python
# Market-like buy: price 5% above current
order_type = {"limit": {"tif": "Ioc"}}
limit_price = current_price * 1.05

# Market-like sell: price 5% below current
limit_price = current_price * 0.95

result = exchange.order(
    name='@156',
    is_buy=True,
    sz=0.079,
    limit_px=limit_price,
    order_type=order_type
)
```

---

## CLI Usage

### Check Balances

```bash
python main.py balances
python main.py bal  # shorthand
```

Output:
```
Hyperliquid Spot Swap
----------------------------------------
Address: 0xB581...19FA

               Spot Balances                
+------------------------------------------+
| Token |    Total | Available | In Orders |
|-------+----------+-----------+-----------|
| USDC  | 0.984211 |  0.984211 |  0.000000 |
| USOL  | 0.152844 |  0.152844 |  0.000000 |
+------------------------------------------+

Perps Account
   Equity: $7.03
   Available: $7.03
   Margin Used: $0.00
```

### List Available Tokens

```bash
python main.py tokens
```

Lists all 400+ spot tokens available for trading.

### Get Token Price

```bash
python main.py price USOL
python main.py price HYPE
```

### Buy Token (specify token amount)

```bash
# Buy 0.1 USOL with USDC
python main.py buy USOL 0.1

# With custom slippage (3%)
python main.py buy USOL 0.1 --slippage 0.03

# Skip confirmation prompt
python main.py buy USOL 0.1 --yes
```

### Sell Token for USDC

```bash
# Sell 0.05 USOL for USDC
python main.py sell USOL 0.05 --yes
```

### Spend USDC Amount

```bash
# Spend $15 USDC to buy USOL (must be >$10)
python main.py spend USOL 15 --yes
```

### Transfer Between Accounts

```bash
# Transfer $10 from perps to spot
python main.py transfer spot 10 --yes

# Transfer $5 from spot to perps
python main.py transfer perps 5 --yes
```

---

## Python API

### Basic Setup

```python
from config import setup_hyperliquid
from spot_swap import (
    swap_to_usdc, 
    swap_from_usdc, 
    swap_usdc_for_value,
    get_spot_price,
    get_spot_pair_name,
)
from balances import (
    get_spot_balances,
    get_perp_balance,
    transfer_to_spot,
    transfer_to_perps,
)

# Initialize (reads PRIVATE_KEY from env)
config = setup_hyperliquid()
print(f"Connected as: {config.wallet.address}")
```

### Check Balances

```python
# Spot balances
for bal in get_spot_balances(config):
    print(f"{bal.coin}: {bal.total} (available: {bal.available})")

# Perps balance
perp = get_perp_balance(config)
print(f"Perps equity: ${perp['equity']:.2f}")
```

### Get Prices

```python
# Current price (handles USOL -> SOL mapping)
price = get_spot_price(config.info, "USOL")
print(f"USOL: ${price:.2f}")
```

### Execute Swaps

```python
# Buy specific token amount
result = swap_from_usdc(config, "USOL", token_amount=0.1)
if result.success:
    print(f"Bought {result.filled_size} USOL @ ${result.avg_price:.2f}")
else:
    print(f"Failed: {result.error}")

# Sell token for USDC
result = swap_to_usdc(config, "USOL", amount=0.05)

# Spend USDC amount (must be >$10)
result = swap_usdc_for_value(config, "USOL", usdc_amount=15.0)
```

### Transfer Funds

```python
# Move USDC from perps to spot
transfer_to_spot(config, 100.0)

# Move USDC from spot to perps  
transfer_to_perps(config, 50.0)
```

### Low-Level Order Access

```python
# Get the pair name for direct order calls
pair_name = get_spot_pair_name(config.info, "USOL")  # '@156'

# Direct order (advanced usage)
result = config.exchange.order(
    name=pair_name,
    is_buy=True,
    sz=0.079,
    limit_px=133.25,
    order_type={"limit": {"tif": "Ioc"}}
)
```

---

## Technical Deep Dive

### How Spot Orders Work Internally

```
1. User calls swap_from_usdc(config, "USOL", 0.1)
   
2. Look up token metadata:
   - Token index: 254 (USOL)
   - Size decimals: 3
   - Pair name: @156 (from universe where tokens=[254,0])

3. Get price from all_mids():
   - Map USOL -> SOL for price lookup
   - Current price: $127

4. Calculate order parameters:
   - Limit price: $127 * 1.05 = $133.35 -> round to $133.35
   - Size: 0.1 -> round to 3 decimals -> 0.1

5. Call exchange.order():
   - SDK builds EIP-712 typed data
   - Signs with wallet private key
   - POSTs to Hyperliquid API

6. Parse response:
   - Check statuses[].filled for fill info
   - Return SwapResult with avgPx, totalSz
```

### EIP-712 Signature Structure

The SDK handles this, but for reference:

```python
# Domain (Hyperliquid specific)
domain = {
    "name": "Exchange",
    "version": "1", 
    "chainId": 42161,  # Arbitrum
    "verifyingContract": "0x..."
}

# Order action type
types = {
    "Order": [
        {"name": "asset", "type": "uint32"},
        {"name": "isBuy", "type": "bool"},
        {"name": "limitPx", "type": "uint64"},
        {"name": "sz", "type": "uint64"},
        {"name": "reduceOnly", "type": "bool"},
        {"name": "orderType", "type": "uint8"},
        ...
    ]
}
```

---

## Troubleshooting

### "Order must have minimum value of 10 USDC"

Your order size * price is less than $10. Increase the size:

```python
min_value = 10.0
price = get_spot_price(config.info, token_name)
min_size = (min_value / price) * 1.05  # 5% buffer
```

### "Price must be divisible by tick size"

Round price to 2 decimals:

```python
limit_price = round(raw_price, 2)
```

### "No price data for token: USOL"

Use the price key mapping for wrapped tokens:

```python
PRICE_KEY_MAP = {"USOL": "SOL", "UBTC": "BTC", ...}
price_key = PRICE_KEY_MAP.get(token_name, token_name)
```

### "'Exchange' object has no attribute 'spot_order'"

Use `exchange.order()` with the pair name instead:

```python
pair_name = get_spot_pair_name(config.info, "USOL")  # '@156'
exchange.order(name=pair_name, ...)
```

### Insufficient balance

Check which account has funds and transfer if needed:

```python
spot_usdc = get_spot_balance(config, "USDC").available
perp_usdc = get_perp_balance(config)["available"]

if spot_usdc < needed:
    transfer_to_spot(config, needed - spot_usdc + 1)
```

---

## API Reference

### Swap Functions (`spot_swap.py`)

| Function | Description |
|----------|-------------|
| `swap_to_usdc(config, token, amount, ...)` | Sell token for USDC |
| `swap_from_usdc(config, token, amount, ...)` | Buy token with USDC |
| `swap_usdc_for_value(config, token, usdc_amount, ...)` | Spend specific USDC amount |
| `get_spot_price(info, token)` | Get current mid price |
| `get_spot_pair_name(info, token)` | Get pair name (e.g., '@156') |
| `get_token_decimals(info, token)` | Get size decimals |
| `get_available_tokens(info)` | List all tradeable tokens |
| `get_token_info(info, token)` | Get token metadata |

### Balance Functions (`balances.py`)

| Function | Description |
|----------|-------------|
| `get_spot_balances(config)` | Get all spot token balances |
| `get_spot_balance(config, token)` | Get specific token balance |
| `get_spot_usdc_balance(config)` | Get USDC in spot |
| `get_perp_balance(config)` | Get perps account balance |
| `transfer_to_spot(config, amount)` | Transfer USDC to spot |
| `transfer_to_perps(config, amount)` | Transfer USDC to perps |
| `ensure_spot_usdc(config, amount)` | Auto-transfer if needed |
| `print_balances(config)` | Pretty-print all balances |

### Config Functions (`config.py`)

| Function | Description |
|----------|-------------|
| `setup_hyperliquid(private_key, network)` | Initialize connection |
| `load_private_key()` | Load key from env/.env |
| `get_default_slippage()` | Get slippage from env (default 5%) |

### Data Types

```python
@dataclass
class SwapResult:
    success: bool
    order_id: Optional[str]
    filled_size: float
    avg_price: float
    total_cost: float
    raw_response: Dict[str, Any]
    error: Optional[str] = None

@dataclass
class TokenBalance:
    coin: str
    total: float
    available: float
    hold: float
```

---

## License

MIT
