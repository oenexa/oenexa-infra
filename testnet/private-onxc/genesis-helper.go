// Run only inside a temporary checkout of the pinned oenexa-node revision.
package main

import (
	"fmt"
	"os"

	"github.com/oenexa/oenexa/internal/core"
	"github.com/oenexa/oenexa/internal/crypto"
)

func main() {
	if len(os.Args) != 5 {
		panic("four ordered public validator addresses required")
	}
	var addresses [][crypto.AddressSize]byte
	for _, raw := range os.Args[1:] {
		address, err := crypto.HexToAddress(raw)
		if err != nil {
			panic(err)
		}
		addresses = append(addresses, address)
	}
	cfg := core.DefaultGenesisConfig(addresses)
	cfg.ChainID = 2
	if err := cfg.Validate(); err != nil {
		panic(err)
	}
	fmt.Println(crypto.ToHex(cfg.Build().Hash))
}
