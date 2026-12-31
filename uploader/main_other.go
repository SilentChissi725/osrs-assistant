//go:build !windows

// For tests and for developers: link, then send one time.
package main

import (
	"context"
	"fmt"
	"os"
)

func main() {
	if len(os.Args) != 4 {
		fmt.Println("use: uploader <folder of the plugin> <settings file> <link text, or - if linked>")
		os.Exit(2)
	}
	u := NewUploader(os.Args[1], os.Args[2], func(text string) { fmt.Println(text) })
	if os.Args[3] != "-" {
		if err := u.Link(context.Background(), os.Args[3]); err != nil {
			fmt.Println("Problem:", err)
			os.Exit(1)
		}
	}
	if err := u.Check(context.Background()); err != nil {
		fmt.Println("Problem:", err)
		os.Exit(1)
	}
}
