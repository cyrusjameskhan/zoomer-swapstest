"""
Hyperliquid Balance & Transfer Utilities

Functions for checking spot/perp balances and transferring funds between accounts.
"""

from typing import Dict, List, Optional
from dataclasses import dataclass

from hyperliquid.info import Info
from hyperliquid.exchange import Exchange

from config import HyperliquidConfig


# ─────────────────────────────────────────────────────────────────────────────
# Data Types
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class TokenBalance:
    """Balance for a single token."""
    coin: str
    total: float
    available: float
    hold: float  # Amount held in open orders


@dataclass  
class AccountBalances:
    """Complete account balance information."""
    spot_balances: List[TokenBalance]
    perp_equity: float
    perp_available: float
    total_value_usd: float


# ─────────────────────────────────────────────────────────────────────────────
# Spot Balances
# ─────────────────────────────────────────────────────────────────────────────

def get_spot_balances(config: HyperliquidConfig) -> List[TokenBalance]:
    """
    Get all spot token balances.
    
    Returns:
        List of TokenBalance for each token with non-zero balance
    
    Example:
        >>> balances = get_spot_balances(config)
        >>> for bal in balances:
        ...     print(f"{bal.coin}: {bal.total}")
    """
    user_state = config.info.spot_user_state(config.wallet.address)
    balances = []
    
    for bal in user_state.get("balances", []):
        total = float(bal.get("total", 0))
        hold = float(bal.get("hold", 0))
        
        balances.append(TokenBalance(
            coin=bal["coin"],
            total=total,
            available=total - hold,
            hold=hold
        ))
    
    return balances


def get_spot_balance(config: HyperliquidConfig, token_name: str) -> TokenBalance:
    """
    Get balance for a specific spot token.
    
    Args:
        config: HyperliquidConfig
        token_name: Token symbol (e.g., 'HYPE', 'USDC')
    
    Returns:
        TokenBalance for the specified token (zeros if not held)
    
    Example:
        >>> hype_bal = get_spot_balance(config, "HYPE")
        >>> print(f"HYPE balance: {hype_bal.total}")
    """
    token_name = token_name.upper()
    balances = get_spot_balances(config)
    
    for bal in balances:
        if bal.coin.upper() == token_name:
            return bal
    
    # Token not found = zero balance
    return TokenBalance(
        coin=token_name,
        total=0.0,
        available=0.0,
        hold=0.0
    )


def get_spot_usdc_balance(config: HyperliquidConfig) -> float:
    """
    Get available USDC balance in spot account.
    
    Returns:
        Available USDC balance (not held in orders)
    """
    bal = get_spot_balance(config, "USDC")
    return bal.available


# ─────────────────────────────────────────────────────────────────────────────
# Perp Balances
# ─────────────────────────────────────────────────────────────────────────────

def get_perp_balance(config: HyperliquidConfig) -> Dict[str, float]:
    """
    Get perpetuals account balance info.
    
    Returns:
        Dict with 'equity', 'available', 'margin_used' keys
    
    Example:
        >>> perp = get_perp_balance(config)
        >>> print(f"Available margin: ${perp['available']:.2f}")
    """
    user_state = config.info.user_state(config.wallet.address)
    
    margin_summary = user_state.get("marginSummary", {})
    
    return {
        "equity": float(margin_summary.get("accountValue", 0)),
        "available": float(margin_summary.get("totalRawUsd", 0)),
        "margin_used": float(margin_summary.get("totalMarginUsed", 0))
    }


def get_perp_usdc_balance(config: HyperliquidConfig) -> float:
    """
    Get available USDC in perpetuals account.
    
    Returns:
        Available withdrawable balance in perps account
    """
    perp = get_perp_balance(config)
    return perp["available"]


# ─────────────────────────────────────────────────────────────────────────────
# Combined View
# ─────────────────────────────────────────────────────────────────────────────

def get_all_balances(config: HyperliquidConfig) -> AccountBalances:
    """
    Get complete account balance summary (spot + perps).
    
    Returns:
        AccountBalances with spot tokens, perp equity, and total value
    
    Example:
        >>> bal = get_all_balances(config)
        >>> print(f"Total account value: ${bal.total_value_usd:.2f}")
    """
    spot_balances = get_spot_balances(config)
    perp = get_perp_balance(config)
    
    # Calculate total spot value (simplified: just sum totals)
    # Note: For accurate USD value, you'd need to multiply by prices
    spot_usdc = sum(b.total for b in spot_balances if b.coin.upper() == "USDC")
    
    return AccountBalances(
        spot_balances=spot_balances,
        perp_equity=perp["equity"],
        perp_available=perp["available"],
        total_value_usd=spot_usdc + perp["equity"]  # Simplified estimate
    )


def print_balances(config: HyperliquidConfig) -> None:
    """Print formatted balance summary to console."""
    from rich.console import Console
    from rich.table import Table
    
    console = Console()
    
    # Spot balances table
    spot_balances = get_spot_balances(config)
    
    if spot_balances:
        table = Table(title="Spot Balances")
        table.add_column("Token", style="cyan")
        table.add_column("Total", justify="right", style="green")
        table.add_column("Available", justify="right")
        table.add_column("In Orders", justify="right", style="yellow")
        
        for bal in spot_balances:
            table.add_row(
                bal.coin,
                f"{bal.total:.6f}",
                f"{bal.available:.6f}",
                f"{bal.hold:.6f}"
            )
        
        console.print(table)
    else:
        console.print("[yellow]No spot balances found[/yellow]")
    
    # Perp balance
    perp = get_perp_balance(config)
    console.print()
    console.print(f"[bold]Perps Account[/bold]")
    console.print(f"   Equity: [green]${perp['equity']:.2f}[/green]")
    console.print(f"   Available: ${perp['available']:.2f}")
    console.print(f"   Margin Used: ${perp['margin_used']:.2f}")


# ─────────────────────────────────────────────────────────────────────────────
# Transfers (Perps ↔ Spot)
# ─────────────────────────────────────────────────────────────────────────────

def transfer_to_spot(config: HyperliquidConfig, usdc_amount: float) -> Dict:
    """
    Transfer USDC from perpetuals account to spot account.
    
    Args:
        config: HyperliquidConfig
        usdc_amount: Amount of USDC to transfer
    
    Returns:
        Transaction result dict
    
    Example:
        >>> # Transfer $100 from perps to spot for trading
        >>> result = transfer_to_spot(config, 100.0)
    """
    return config.exchange.usd_class_transfer(
        amount=usdc_amount,
        to_perp=False  # False = transfer TO spot
    )


def transfer_to_perps(config: HyperliquidConfig, usdc_amount: float) -> Dict:
    """
    Transfer USDC from spot account to perpetuals account.
    
    Args:
        config: HyperliquidConfig
        usdc_amount: Amount of USDC to transfer
    
    Returns:
        Transaction result dict
    
    Example:
        >>> # Transfer $100 from spot back to perps
        >>> result = transfer_to_perps(config, 100.0)
    """
    return config.exchange.usd_class_transfer(
        amount=usdc_amount,
        to_perp=True  # True = transfer TO perps
    )


def ensure_spot_usdc(
    config: HyperliquidConfig,
    required_amount: float,
    auto_transfer: bool = True
) -> bool:
    """
    Ensure spot account has enough USDC, optionally transferring from perps.
    
    Args:
        config: HyperliquidConfig
        required_amount: Minimum USDC needed in spot
        auto_transfer: If True, automatically transfer from perps if needed
    
    Returns:
        True if spot has sufficient USDC (after transfer if applicable)
    
    Example:
        >>> # Make sure we have $500 in spot for trading
        >>> if ensure_spot_usdc(config, 500.0):
        ...     result = swap_from_usdc(config, "SOL", 2.0)
    """
    spot_usdc = get_spot_usdc_balance(config)
    
    if spot_usdc >= required_amount:
        return True
    
    if not auto_transfer:
        return False
    
    # Check if perps has enough
    perp_available = get_perp_usdc_balance(config)
    shortfall = required_amount - spot_usdc
    
    if perp_available < shortfall:
        return False  # Not enough funds anywhere
    
    # Transfer the shortfall (plus a small buffer)
    transfer_amount = shortfall * 1.01  # 1% buffer
    transfer_to_spot(config, transfer_amount)
    
    return True
