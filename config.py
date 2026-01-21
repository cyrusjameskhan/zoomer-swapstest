"""
Hyperliquid Spot Swap Configuration

Handles wallet setup, API connections, and network configuration.
"""

import os
from typing import Optional
from dataclasses import dataclass

from eth_account import Account
from eth_account.signers.local import LocalAccount
from hyperliquid.info import Info
from hyperliquid.exchange import Exchange
from hyperliquid.utils.constants import MAINNET_API_URL, TESTNET_API_URL


@dataclass
class HyperliquidConfig:
    """Configuration container for Hyperliquid connection."""
    wallet: LocalAccount
    info: Info
    exchange: Exchange
    network: str
    base_url: str


def load_private_key() -> str:
    """
    Load private key from environment variable.
    Supports both with and without '0x' prefix.
    """
    # Try loading from .env file if python-dotenv is available
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    
    private_key = os.getenv("PRIVATE_KEY")
    
    if not private_key:
        raise ValueError(
            "PRIVATE_KEY environment variable not set.\n"
            "Set it via: export PRIVATE_KEY=your_key_here\n"
            "Or create a .env file with: PRIVATE_KEY=your_key_here"
        )
    
    # Ensure 0x prefix
    if not private_key.startswith("0x"):
        private_key = f"0x{private_key}"
    
    return private_key


def setup_hyperliquid(
    private_key: Optional[str] = None,
    network: str = "mainnet",
    skip_ws: bool = True
) -> HyperliquidConfig:
    """
    Initialize Hyperliquid connection with wallet, Info, and Exchange clients.
    
    Args:
        private_key: Wallet private key. If None, loads from PRIVATE_KEY env var.
        network: "mainnet" or "testnet"
        skip_ws: Skip WebSocket connection (True for simple operations)
    
    Returns:
        HyperliquidConfig with wallet, info, and exchange instances
    
    Example:
        >>> config = setup_hyperliquid()
        >>> print(f"Connected as: {config.wallet.address}")
    """
    # Load key
    if private_key is None:
        private_key = load_private_key()
    elif not private_key.startswith("0x"):
        private_key = f"0x{private_key}"
    
    # Determine network URL
    network = network.lower()
    if network == "mainnet":
        base_url = MAINNET_API_URL
    elif network == "testnet":
        base_url = TESTNET_API_URL
    else:
        raise ValueError(f"Unknown network: {network}. Use 'mainnet' or 'testnet'")
    
    # Create wallet from private key
    wallet = Account.from_key(private_key)
    
    # Initialize Info client (read operations)
    info = Info(base_url=base_url, skip_ws=skip_ws)
    
    # Initialize Exchange client (write operations)
    exchange = Exchange(wallet, base_url)
    
    return HyperliquidConfig(
        wallet=wallet,
        info=info,
        exchange=exchange,
        network=network,
        base_url=base_url
    )


def get_default_slippage() -> float:
    """Get default slippage from environment or return 5%."""
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    
    slippage = os.getenv("SLIPPAGE", "0.05")
    return float(slippage)
