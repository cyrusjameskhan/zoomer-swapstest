"""
Hyperliquid Spot Swap Module

Provides simple functions for spot token swaps on Hyperliquid.
Supports market orders (IOC) and limit orders (GTC).
"""

from typing import Optional, Dict, Any, List, Literal
from dataclasses import dataclass

from hyperliquid.info import Info
from hyperliquid.exchange import Exchange

from config import HyperliquidConfig, get_default_slippage


# ─────────────────────────────────────────────────────────────────────────────
# Data Types
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class SwapResult:
    """Result of a swap operation."""
    success: bool
    order_id: Optional[str]
    filled_size: float
    avg_price: float
    total_cost: float
    raw_response: Dict[str, Any]
    error: Optional[str] = None


@dataclass
class TokenInfo:
    """Information about a spot token."""
    name: str
    index: int
    decimals: int
    token_id: str


# ─────────────────────────────────────────────────────────────────────────────
# Spot Market Info
# ─────────────────────────────────────────────────────────────────────────────

def get_spot_meta(info: Info) -> Dict[str, Any]:
    """
    Get spot market metadata including all available tokens.
    
    Returns:
        Dict containing 'tokens' list and 'universe' of spot pairs
    """
    return info.spot_meta()


def get_available_tokens(info: Info) -> List[str]:
    """
    Get list of all available spot token names.
    
    Example:
        >>> tokens = get_available_tokens(config.info)
        >>> print(tokens)  # ['HYPE', 'SOL', 'ETH', ...]
    """
    meta = info.spot_meta()
    return [t['name'] for t in meta.get('tokens', [])]


def get_token_info(info: Info, token_name: str) -> TokenInfo:
    """
    Get detailed info for a specific spot token.
    
    Args:
        info: Hyperliquid Info client
        token_name: Token symbol (e.g., 'HYPE', 'SOL')
    
    Returns:
        TokenInfo with name, index, decimals, and token_id
    
    Raises:
        ValueError: If token not found in spot markets
    """
    meta = info.spot_meta()
    token_name = token_name.upper()
    
    for token in meta.get('tokens', []):
        if token['name'].upper() == token_name:
            return TokenInfo(
                name=token['name'],
                index=token['index'],
                decimals=token.get('szDecimals', 8),
                token_id=token.get('tokenId', '')
            )
    
    available = [t['name'] for t in meta.get('tokens', [])]
    raise ValueError(
        f"Token '{token_name}' not found in spot markets.\n"
        f"Available tokens: {available}"
    )


# Price key mapping for wrapped/bridged tokens
# Spot token name -> price feed key
PRICE_KEY_MAP = {
    "USOL": "SOL",
    "UBTC": "BTC",
    "UETH": "ETH",
    "UBONK": "BONK",
    "UDOGE": "DOGE",
    "UMOG": "MOG",
    "UWLD": "WLD",
    "UMON": "MON",
}


def get_spot_price(info: Info, token_name: str) -> float:
    """
    Get current mid price for a spot token.
    
    Args:
        info: Hyperliquid Info client
        token_name: Token symbol (e.g., 'HYPE', 'USOL')
    
    Returns:
        Current mid price in USDC
    """
    mids = info.all_mids()
    token_name = token_name.upper()
    
    # Check for price key mapping (wrapped tokens)
    price_key = PRICE_KEY_MAP.get(token_name, token_name)
    
    if price_key not in mids:
        # Try the original name too
        if token_name not in mids:
            raise ValueError(f"No price data for token: {token_name}")
        price_key = token_name
    
    return float(mids[price_key])


# ─────────────────────────────────────────────────────────────────────────────
# Spot Pair Lookup
# ─────────────────────────────────────────────────────────────────────────────

def get_spot_pair_name(info: Info, token_name: str) -> str:
    """
    Get the spot pair name (e.g., '@156' for USOL) for use with exchange.order().
    
    Hyperliquid spot pairs use '@index' format where index is the pair index.
    """
    token_name = token_name.upper()
    meta = info.spot_meta()
    
    # Find the token index
    token_index = None
    for token in meta.get('tokens', []):
        if token['name'].upper() == token_name:
            token_index = token['index']
            break
    
    if token_index is None:
        raise ValueError(f"Token '{token_name}' not found in spot markets")
    
    # Find the pair containing this token (token_index, 0) where 0 is USDC
    for pair in meta.get('universe', []):
        tokens = pair.get('tokens', [])
        if len(tokens) == 2 and tokens[0] == token_index and tokens[1] == 0:
            return pair['name']  # e.g., '@156' or 'PURR/USDC'
    
    raise ValueError(f"No USDC pair found for token '{token_name}'")


def get_token_decimals(info: Info, token_name: str) -> int:
    """Get the size decimals for a token."""
    token_name = token_name.upper()
    meta = info.spot_meta()
    
    for token in meta.get('tokens', []):
        if token['name'].upper() == token_name:
            return token.get('szDecimals', 8)
    
    return 8  # Default


# ─────────────────────────────────────────────────────────────────────────────
# Spot Swaps
# ─────────────────────────────────────────────────────────────────────────────

def swap_to_usdc(
    config: HyperliquidConfig,
    token_name: str,
    amount: float,
    limit_price: Optional[float] = None,
    slippage: Optional[float] = None,
    order_type: Literal["market", "limit"] = "market"
) -> SwapResult:
    """
    Sell a token for USDC (e.g., HYPE -> USDC).
    
    Args:
        config: HyperliquidConfig with exchange and info clients
        token_name: Token to sell (e.g., 'HYPE', 'USOL')
        amount: Amount of token to sell
        limit_price: Price in USDC. If None, uses market price with slippage
        slippage: Slippage tolerance (e.g., 0.05 = 5%). Default from env or 5%
        order_type: "market" (IOC) or "limit" (GTC)
    
    Returns:
        SwapResult with success status and fill details
    
    Example:
        >>> result = swap_to_usdc(config, "HYPE", 10.0)
        >>> print(f"Received ~${result.total_cost:.2f} USDC")
    """
    token_name = token_name.upper()
    
    try:
        # Get pair name and token decimals
        pair_name = get_spot_pair_name(config.info, token_name)
        decimals = get_token_decimals(config.info, token_name)
        
        # Round amount to proper decimals
        amount = round(amount, decimals)
        
        # Determine price
        if limit_price is None:
            if slippage is None:
                slippage = get_default_slippage()
            
            mark_price = get_spot_price(config.info, token_name)
            # Selling: use price below market (aggressive to fill)
            limit_price = mark_price * (1 - slippage)
        
        # Round price to 2 decimals (tick size)
        limit_price = round(limit_price, 2)
        
        # Build order type
        if order_type == "market":
            ot = {"limit": {"tif": "Ioc"}}  # Immediate-or-Cancel = market-like
        else:
            ot = {"limit": {"tif": "Gtc"}}  # Good-til-Cancelled = limit
        
        result = config.exchange.order(
            name=pair_name,    # e.g., '@156' for USOL/USDC
            is_buy=False,      # Selling token for USDC
            sz=amount,
            limit_px=limit_price,
            order_type=ot
        )
        
        return _parse_order_result(result, amount, limit_price)
    
    except Exception as e:
        return SwapResult(
            success=False,
            order_id=None,
            filled_size=0.0,
            avg_price=0.0,
            total_cost=0.0,
            raw_response={},
            error=str(e)
        )


def swap_from_usdc(
    config: HyperliquidConfig,
    token_name: str,
    token_amount: float,
    limit_price: Optional[float] = None,
    slippage: Optional[float] = None,
    order_type: Literal["market", "limit"] = "market"
) -> SwapResult:
    """
    Buy a token with USDC (e.g., USDC -> USOL).
    
    Args:
        config: HyperliquidConfig with exchange and info clients
        token_name: Token to buy (e.g., 'USOL', 'HYPE')
        token_amount: Amount of token to buy
        limit_price: Max price in USDC. If None, uses market price with slippage
        slippage: Slippage tolerance (e.g., 0.05 = 5%). Default from env or 5%
        order_type: "market" (IOC) or "limit" (GTC)
    
    Returns:
        SwapResult with success status and fill details
    
    Example:
        >>> result = swap_from_usdc(config, "USOL", 0.5)
        >>> print(f"Spent ~${result.total_cost:.2f} USDC")
    """
    token_name = token_name.upper()
    
    try:
        # Get pair name and token decimals
        pair_name = get_spot_pair_name(config.info, token_name)
        decimals = get_token_decimals(config.info, token_name)
        
        # Round amount to proper decimals
        token_amount = round(token_amount, decimals)
        
        # Determine price
        if limit_price is None:
            if slippage is None:
                slippage = get_default_slippage()
            
            mark_price = get_spot_price(config.info, token_name)
            # Buying: use price above market (aggressive to fill)
            limit_price = mark_price * (1 + slippage)
        
        # Round price to 2 decimals (tick size)
        limit_price = round(limit_price, 2)
        
        # Build order type
        if order_type == "market":
            ot = {"limit": {"tif": "Ioc"}}
        else:
            ot = {"limit": {"tif": "Gtc"}}
        
        result = config.exchange.order(
            name=pair_name,     # e.g., '@156' for USOL/USDC
            is_buy=True,        # Buying token with USDC
            sz=token_amount,
            limit_px=limit_price,
            order_type=ot
        )
        
        return _parse_order_result(result, token_amount, limit_price)
    
    except Exception as e:
        return SwapResult(
            success=False,
            order_id=None,
            filled_size=0.0,
            avg_price=0.0,
            total_cost=0.0,
            raw_response={},
            error=str(e)
        )


def swap_usdc_for_value(
    config: HyperliquidConfig,
    token_name: str,
    usdc_amount: float,
    slippage: Optional[float] = None,
    order_type: Literal["market", "limit"] = "market"
) -> SwapResult:
    """
    Buy a token by specifying USDC amount to spend (e.g., spend $100 USDC on USOL).
    
    Note: Most spot pairs have a $10 minimum order value.
    
    Args:
        config: HyperliquidConfig with exchange and info clients
        token_name: Token to buy (e.g., 'USOL', 'HYPE')
        usdc_amount: Amount of USDC to spend (minimum $10 for most pairs)
        slippage: Slippage tolerance (e.g., 0.05 = 5%). Default from env or 5%
        order_type: "market" (IOC) or "limit" (GTC)
    
    Returns:
        SwapResult with success status and fill details
    
    Example:
        >>> result = swap_usdc_for_value(config, "USOL", 100.0)
        >>> print(f"Bought {result.filled_size} USOL")
    """
    if slippage is None:
        slippage = get_default_slippage()
    
    # Get token decimals for proper rounding
    decimals = get_token_decimals(config.info, token_name)
    
    # Get current price to calculate token amount
    mark_price = get_spot_price(config.info, token_name)
    
    # Calculate how many tokens we can buy (accounting for slippage on price)
    effective_price = mark_price * (1 + slippage)
    token_amount = usdc_amount / effective_price
    
    # Round up slightly to ensure we meet minimum value requirements
    # Add 1% buffer to account for rounding
    token_amount = round(token_amount * 1.01, decimals)
    
    return swap_from_usdc(
        config=config,
        token_name=token_name,
        token_amount=token_amount,
        slippage=slippage,
        order_type=order_type
    )


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _parse_order_result(
    result: Dict[str, Any],
    requested_size: float,
    limit_price: float
) -> SwapResult:
    """Parse raw order response into SwapResult."""
    
    # Check for success
    status = result.get("status", "")
    
    if status == "ok":
        response = result.get("response", {})
        data = response.get("data", {})
        
        # Get statuses (filled orders)
        statuses = data.get("statuses", [])
        
        filled_size = 0.0
        total_value = 0.0
        order_id = None
        error_msg = None
        
        for s in statuses:
            if "filled" in s:
                filled = s["filled"]
                filled_size += float(filled.get("totalSz", 0))
                # If we have avgPx, use it; otherwise estimate
                if "avgPx" in filled:
                    total_value += float(filled["totalSz"]) * float(filled["avgPx"])
                order_id = filled.get("oid")
            elif "resting" in s:
                # Order is resting (limit order placed)
                resting = s["resting"]
                order_id = resting.get("oid")
            elif "error" in s:
                # Order error (e.g., minimum value not met)
                error_msg = s["error"]
        
        # If we got an error in statuses, return failure
        if error_msg:
            return SwapResult(
                success=False,
                order_id=None,
                filled_size=0.0,
                avg_price=0.0,
                total_cost=0.0,
                raw_response=result,
                error=error_msg
            )
        
        avg_price = total_value / filled_size if filled_size > 0 else limit_price
        
        return SwapResult(
            success=filled_size > 0,  # Success only if something filled
            order_id=str(order_id) if order_id else None,
            filled_size=filled_size,
            avg_price=avg_price,
            total_cost=total_value if total_value > 0 else filled_size * limit_price,
            raw_response=result
        )
    else:
        # Error case
        error_msg = result.get("response", str(result))
        return SwapResult(
            success=False,
            order_id=None,
            filled_size=0.0,
            avg_price=0.0,
            total_cost=0.0,
            raw_response=result,
            error=str(error_msg)
        )
