package main

import (
	"log"
	"net/http"

	"github.com/coder/websocket"
)

func wsHandler(w http.ResponseWriter, r *http.Request) {
	c, err := websocket.Accept(w, r, &websocket.AcceptOptions{
		OriginPatterns: []string{"localhost:*"},
	})
	if err != nil {
		return
	}
	defer c.CloseNow()

	for {
		typ, data, err := c.Read(r.Context())
		if err != nil {
			return
		}
		err = c.Write(r.Context(), typ, data)
		if err != nil {
			return
		}
	}

}

func main() {
	http.HandleFunc("/ws/", wsHandler)
	err := http.ListenAndServe(":8081", nil)
	if err != nil {
		log.Fatal(err)
	}
}
