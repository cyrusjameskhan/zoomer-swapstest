#!/usr/bin/env python3
"""
Hyperliquid Spot Swap CLI

Command-line interface for spot token swaps on Hyperliquid.

Usage:
    python main.py balances                         # Show all balances
    python main.py price HYPE                       # Get token price
    python main.py tokens                           # List available tokens
    python main.py sell HYPE 10                     # Sell 10 HYPE for USDC
    python main.py buy SOL 0.5                      # Buy 0.5 SOL with USDC
    python main.py spend SOL 100                    # Spend $100 USDC on SOL
    python main.py transfer spot 100                # Transfer $100 to spot
    python main.py transfer perps 100               # Transfer $100 to perps
"""

import sys
import argparse
from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from config import setup_hyperliquid, get_default_slippage
from spot_swap import (
    swap_to_usdc,
    swap_from_usdc,
    swap_usdc_for_value,
    get_available_tokens,
    get_spot_price,
    get_token_info,
)
from balances import (
    print_balances,
    get_spot_balance,
    get_perp_balance,
    transfer_to_spot,
    transfer_to_perps,
)


console = Console()


def cmd_balances(args):
    """Show account balances."""
    config = setup_hyperliquid()
    console.print(f"\n[dim]Address: {config.wallet.address}[/dim]\n")
    print_balances(config)


def cmd_tokens(args):
    """List available spot tokens."""
    config = setup_hyperliquid()
    tokens = get_available_tokens(config.info)
    
    table = Table(title="Available Spot Tokens")
    table.add_column("#", style="dim")
    table.add_column("Token", style="cyan bold")
    
    for i, token in enumerate(tokens, 1):
        table.add_row(str(i), token)
    
    console.print(table)
    console.print(f"\n[dim]Total: {len(tokens)} tokens available for spot trading[/dim]")


def cmd_price(args):
    """Get current price for a token."""
    config = setup_hyperliquid()
    token = args.token.upper()
    
    try:
        price = get_spot_price(config.info, token)
        info = get_token_info(config.info, token)
        
        console.print(Panel(
            f"[bold cyan]{token}[/bold cyan]\n"
            f"Price: [green]${price:.4f}[/green] USDC\n"
            f"Decimals: {info.decimals}",
            title="Token Price"
        ))
    except ValueError as e:
        console.print(f"[red]Error:[/red] {e}")
        sys.exit(1)


def cmd_sell(args):
    """Sell token for USDC."""
    config = setup_hyperliquid()
    token = args.token.upper()
    amount = args.amount
    slippage = args.slippage or get_default_slippage()
    
    # Show preview
    try:
        price = get_spot_price(config.info, token)
        min_price = price * (1 - slippage)
        expected_usdc = amount * min_price
        
        console.print(f"\n[bold]Selling {amount} {token} for USDC[/bold]")
        console.print(f"  Current price: ${price:.4f}")
        console.print(f"  Min price (with {slippage*100:.1f}% slippage): ${min_price:.4f}")
        console.print(f"  Expected minimum: ~${expected_usdc:.2f} USDC\n")
        
        if not args.yes:
            if not console.input("[yellow]Proceed? (y/N):[/yellow] ").lower().startswith("y"):
                console.print("[dim]Cancelled[/dim]")
                return
        
        # Execute swap
        result = swap_to_usdc(config, token, amount, slippage=slippage)
        
        if result.success:
            console.print(f"\n[green]SUCCESS: Swap completed![/green]")
            console.print(f"  Filled: {result.filled_size} {token}")
            console.print(f"  Avg price: ${result.avg_price:.4f}")
            console.print(f"  Received: ~${result.total_cost:.2f} USDC")
        else:
            console.print(f"\n[red]FAILED:[/red] {result.error}")
            
    except ValueError as e:
        console.print(f"[red]Error:[/red] {e}")
        sys.exit(1)


def cmd_buy(args):
    """Buy token with USDC."""
    config = setup_hyperliquid()
    token = args.token.upper()
    amount = args.amount
    slippage = args.slippage or get_default_slippage()
    
    try:
        price = get_spot_price(config.info, token)
        max_price = price * (1 + slippage)
        max_cost = amount * max_price
        
        console.print(f"\n[bold]Buying {amount} {token} with USDC[/bold]")
        console.print(f"  Current price: ${price:.4f}")
        console.print(f"  Max price (with {slippage*100:.1f}% slippage): ${max_price:.4f}")
        console.print(f"  Maximum cost: ~${max_cost:.2f} USDC\n")
        
        if not args.yes:
            if not console.input("[yellow]Proceed? (y/N):[/yellow] ").lower().startswith("y"):
                console.print("[dim]Cancelled[/dim]")
                return
        
        result = swap_from_usdc(config, token, amount, slippage=slippage)
        
        if result.success:
            console.print(f"\n[green]SUCCESS: Swap completed![/green]")
            console.print(f"  Bought: {result.filled_size} {token}")
            console.print(f"  Avg price: ${result.avg_price:.4f}")
            console.print(f"  Spent: ~${result.total_cost:.2f} USDC")
        else:
            console.print(f"\n[red]FAILED:[/red] {result.error}")
            
    except ValueError as e:
        console.print(f"[red]Error:[/red] {e}")
        sys.exit(1)


def cmd_spend(args):
    """Spend USDC amount on a token."""
    config = setup_hyperliquid()
    token = args.token.upper()
    usdc_amount = args.usdc_amount
    slippage = args.slippage or get_default_slippage()
    
    try:
        price = get_spot_price(config.info, token)
        estimated_tokens = usdc_amount / (price * (1 + slippage))
        
        console.print(f"\n[bold]Spending ${usdc_amount} USDC on {token}[/bold]")
        console.print(f"  Current price: ${price:.4f}")
        console.print(f"  Estimated tokens: ~{estimated_tokens:.6f} {token}\n")
        
        if not args.yes:
            if not console.input("[yellow]Proceed? (y/N):[/yellow] ").lower().startswith("y"):
                console.print("[dim]Cancelled[/dim]")
                return
        
        result = swap_usdc_for_value(config, token, usdc_amount, slippage=slippage)
        
        if result.success:
            console.print(f"\n[green]SUCCESS: Swap completed![/green]")
            console.print(f"  Bought: {result.filled_size} {token}")
            console.print(f"  Avg price: ${result.avg_price:.4f}")
            console.print(f"  Spent: ~${result.total_cost:.2f} USDC")
        else:
            console.print(f"\n[red]FAILED:[/red] {result.error}")
            
    except ValueError as e:
        console.print(f"[red]Error:[/red] {e}")
        sys.exit(1)


def cmd_transfer(args):
    """Transfer USDC between perps and spot."""
    config = setup_hyperliquid()
    direction = args.direction.lower()
    amount = args.amount
    
    console.print(f"\n[bold]Transferring ${amount} USDC to {direction}[/bold]\n")
    
    if not args.yes:
        if not console.input("[yellow]Proceed? (y/N):[/yellow] ").lower().startswith("y"):
            console.print("[dim]Cancelled[/dim]")
            return
    
    try:
        if direction == "spot":
            result = transfer_to_spot(config, amount)
        elif direction in ("perps", "perp"):
            result = transfer_to_perps(config, amount)
        else:
            console.print(f"[red]Invalid direction:[/red] {direction} (use 'spot' or 'perps')")
            sys.exit(1)
        
        if result.get("status") == "ok":
            console.print(f"[green]SUCCESS: Transfer completed![/green]")
        else:
            console.print(f"[red]FAILED:[/red] {result}")
            
    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description="Hyperliquid Spot Swap CLI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s balances              Show all account balances
  %(prog)s tokens                List available spot tokens
  %(prog)s price HYPE            Get current HYPE price
  %(prog)s sell HYPE 10          Sell 10 HYPE for USDC  
  %(prog)s buy SOL 0.5           Buy 0.5 SOL with USDC
  %(prog)s spend SOL 100         Spend $100 USDC on SOL
  %(prog)s transfer spot 100     Move $100 USDC to spot account
  %(prog)s transfer perps 50     Move $50 USDC to perps account
        """
    )
    
    subparsers = parser.add_subparsers(dest="command", help="Commands")
    
    # balances
    p_bal = subparsers.add_parser("balances", aliases=["bal", "b"], help="Show account balances")
    p_bal.set_defaults(func=cmd_balances)
    
    # tokens
    p_tokens = subparsers.add_parser("tokens", aliases=["t"], help="List available spot tokens")
    p_tokens.set_defaults(func=cmd_tokens)
    
    # price
    p_price = subparsers.add_parser("price", aliases=["p"], help="Get token price")
    p_price.add_argument("token", help="Token symbol (e.g., HYPE, SOL)")
    p_price.set_defaults(func=cmd_price)
    
    # sell
    p_sell = subparsers.add_parser("sell", help="Sell token for USDC")
    p_sell.add_argument("token", help="Token to sell (e.g., HYPE)")
    p_sell.add_argument("amount", type=float, help="Amount to sell")
    p_sell.add_argument("-s", "--slippage", type=float, help="Slippage tolerance (e.g., 0.05 for 5%%)")
    p_sell.add_argument("-y", "--yes", action="store_true", help="Skip confirmation")
    p_sell.set_defaults(func=cmd_sell)
    
    # buy
    p_buy = subparsers.add_parser("buy", help="Buy token with USDC")
    p_buy.add_argument("token", help="Token to buy (e.g., SOL)")
    p_buy.add_argument("amount", type=float, help="Amount to buy")
    p_buy.add_argument("-s", "--slippage", type=float, help="Slippage tolerance (e.g., 0.05 for 5%%)")
    p_buy.add_argument("-y", "--yes", action="store_true", help="Skip confirmation")
    p_buy.set_defaults(func=cmd_buy)
    
    # spend
    p_spend = subparsers.add_parser("spend", help="Spend USDC amount on token")
    p_spend.add_argument("token", help="Token to buy (e.g., SOL)")
    p_spend.add_argument("usdc_amount", type=float, help="USDC amount to spend")
    p_spend.add_argument("-s", "--slippage", type=float, help="Slippage tolerance (e.g., 0.05 for 5%%)")
    p_spend.add_argument("-y", "--yes", action="store_true", help="Skip confirmation")
    p_spend.set_defaults(func=cmd_spend)
    
    # transfer
    p_transfer = subparsers.add_parser("transfer", aliases=["xfer"], help="Transfer USDC between accounts")
    p_transfer.add_argument("direction", choices=["spot", "perps", "perp"], help="Destination account")
    p_transfer.add_argument("amount", type=float, help="USDC amount to transfer")
    p_transfer.add_argument("-y", "--yes", action="store_true", help="Skip confirmation")
    p_transfer.set_defaults(func=cmd_transfer)
    
    args = parser.parse_args()
    
    if args.command is None:
        parser.print_help()
        sys.exit(0)
    
    # Print header
    console.print("\n[bold blue]Hyperliquid Spot Swap[/bold blue]")
    console.print("[dim]" + "-" * 40 + "[/dim]")
    
    args.func(args)
    console.print()


if __name__ == "__main__":
    main()
