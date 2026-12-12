package main

import (
	"fmt"
	"runtime"
	"strings"
	"sync"
	"testing"
	"time"
)

// Эти тесты не открывают сеть: клиенты без соединения (conn == nil),
// writePump не запускается, сообщения читаем прямо из c.send.

func testClient(id string) *Client {
	return newClient(nil, id, "user-"+id)
}

func drain(c *Client) []Message {
	var out []Message
	for {
		select {
		case m := <-c.send:
			out = append(out, m)
		default:
			return out
		}
	}
}

func lastMsg(t *testing.T, ms []Message) Message {
	t.Helper()
	if len(ms) == 0 {
		t.Fatal("expected at least one message, got none")
	}
	return ms[len(ms)-1]
}

func memberIDs(ms []MemberInfo) string {
	ids := make([]string, 0, len(ms))
	for _, m := range ms {
		ids = append(ids, m.UserID)
	}
	return strings.Join(ids, ",")
}

func isClosed(c *Client) bool {
	select {
	case <-c.closed:
		return true
	default:
		return false
	}
}

func TestHostHandoverFollowsJoinOrder(t *testing.T) {
	r := newRoom("r")
	a, b, c := testClient("A"), testClient("B"), testClient("C")
	r.handleJoin(a)
	r.handleJoin(b)
	r.handleJoin(c)

	if r.hostID != "A" {
		t.Fatalf("host = %q, want A", r.hostID)
	}

	r.handleLeave(a)
	if r.hostID != "B" {
		t.Fatalf("after A left host = %q, want B", r.hostID)
	}
	m := lastMsg(t, drain(c))
	if m.Type != "members" || m.HostID != "B" || memberIDs(m.Members) != "B,C" {
		t.Fatalf("C got %+v, want members host=B [B,C]", m)
	}

	r.handleLeave(b)
	if r.hostID != "C" {
		t.Fatalf("after B left host = %q, want C", r.hostID)
	}

	r.handleLeave(c)
	if r.hostID != "" || len(r.clients) != 0 || len(r.joinOrder) != 0 {
		t.Fatalf("room not empty: host=%q clients=%d order=%v", r.hostID, len(r.clients), r.joinOrder)
	}
}

func TestHostSurvivesReconnect(t *testing.T) {
	r := newRoom("r")
	a, b := testClient("A"), testClient("B")
	r.handleJoin(a)
	r.handleJoin(b)
	drain(a)
	drain(b)

	a2 := testClient("A") // тот же пользователь, новое соединение
	r.handleJoin(a2)

	if r.hostID != "A" {
		t.Fatalf("host = %q after reconnect, want A", r.hostID)
	}
	if got := memberIDs(r.memberList()); got != "A,B" {
		t.Fatalf("members = %s, want A,B", got)
	}

	old := drain(a)
	if m := lastMsg(t, old); m.Type != "error" || m.Text != "connected from another tab" {
		t.Fatalf("old connection got %+v", m)
	}
	if !isClosed(a) {
		t.Fatal("old connection must be closed")
	}

	snap := drain(a2)
	if len(snap) != 1 || snap[0].Type != "snapshot" || snap[0].HostID != "A" || memberIDs(snap[0].Members) != "A,B" {
		t.Fatalf("new connection got %+v", snap)
	}
	if got := drain(b); len(got) != 0 {
		t.Fatalf("B must not get a members update on replacement, got %+v", got)
	}

	// Старое соединение позже уходит: комната обязана это проигнорировать.
	r.handleLeave(a)
	if len(r.clients) != 2 || r.hostID != "A" || r.clients["A"] != a2 {
		t.Fatalf("old leave broke the room: clients=%d host=%q", len(r.clients), r.hostID)
	}
}

func TestDeadNewcomerDoesNotBecomeGhostHost(t *testing.T) {
	r := newRoom("r")
	dead := testClient("X")
	dead.close() // как будто соединение оборвалось до обработки join
	r.handleJoin(dead)

	if len(r.clients) != 0 || len(r.joinOrder) != 0 || r.hostID != "" {
		t.Fatalf("ghost left behind: clients=%d order=%v host=%q", len(r.clients), r.joinOrder, r.hostID)
	}

	live := testClient("Y")
	r.handleJoin(live)
	if r.hostID != "Y" {
		t.Fatalf("host = %q, want Y", r.hostID)
	}
}

func TestSlowClientIsKickedAndOthersGetFreshList(t *testing.T) {
	r := newRoom("r")
	a, b, slow := testClient("A"), testClient("B"), testClient("S")
	r.handleJoin(a)
	r.handleJoin(b)
	r.handleJoin(slow)
	drain(a)
	drain(b)
	drain(slow)

	for i := 0; i < cap(slow.send); i++ { // забиваем очередь, клиент "завис"
		slow.trySend(Message{Type: "noise"})
	}

	d := testClient("D")
	r.handleJoin(d)

	if !isClosed(slow) {
		t.Fatal("slow client must be closed")
	}
	if _, ok := r.clients["S"]; ok {
		t.Fatal("slow client must be removed from the room")
	}
	m := lastMsg(t, drain(a))
	if m.Type != "members" || memberIDs(m.Members) != "A,B,D" {
		t.Fatalf("A got %+v, want members A,B,D", m)
	}
}

func TestMemberOrderIsStable(t *testing.T) {
	r := newRoom("r")
	for _, id := range []string{"A", "B", "C", "D", "E"} {
		r.handleJoin(testClient(id))
	}
	for i := 0; i < 50; i++ {
		if got := memberIDs(r.memberList()); got != "A,B,C,D,E" {
			t.Fatalf("order = %s", got)
		}
	}
}

func TestJoinLeaveStress(t *testing.T) {
	before := runtime.NumGoroutine()
	s := &server{rooms: make(map[string]*Room)}

	var wg sync.WaitGroup
	for g := 0; g < 40; g++ {
		wg.Add(1)
		go func(g int) {
			defer wg.Done()
			for i := 0; i < 300; i++ {
				// 6 userID на 40 горутин: постоянно срабатывает путь замены соединения.
				c := testClient(fmt.Sprintf("u%d", g%6))
				room, errText := s.joinRoom(fmt.Sprintf("room-%d", i%3), c)
				if errText != "" {
					continue
				}
				if i%5 == 0 {
					time.Sleep(time.Microsecond)
				}
				s.leaveRoom(room, c)
			}
		}(g)
	}
	wg.Wait()

	deadline := time.Now().Add(3 * time.Second)
	for {
		s.mu.Lock()
		n := len(s.rooms)
		s.mu.Unlock()
		if n == 0 && runtime.NumGoroutine() <= before+2 {
			return
		}
		if time.Now().After(deadline) {
			t.Fatalf("leak: rooms=%d goroutines=%d (before=%d)", n, runtime.NumGoroutine(), before)
		}
		time.Sleep(10 * time.Millisecond)
	}
}

func TestRoomLimits(t *testing.T) {
	s := &server{rooms: make(map[string]*Room)}

	var r *Room
	for i := 0; i < maxClientsPerRoom; i++ {
		var errText string
		r, errText = s.joinRoom("full", testClient(fmt.Sprintf("u%d", i)))
		if errText != "" {
			t.Fatalf("join %d: %s", i, errText)
		}
	}
	if _, errText := s.joinRoom("full", testClient("extra")); errText != "room is full" {
		t.Fatalf("got %q, want room is full", errText)
	}
	_ = r
}
