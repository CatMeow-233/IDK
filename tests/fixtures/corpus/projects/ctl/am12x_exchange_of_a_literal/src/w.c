#include "w.h"
typedef struct job { int id; struct job *next; } job;
static job *head;
static int (*row)[2];
static int state;
static int w_advance(int step)
{
    int old = -1;
    switch (step) {
    case 0:
        state = 1;
        break;
    case 1:
        __atomic_exchange(&state, &(int){ 2 }, &old, __ATOMIC_SEQ_CST);
        break;
    default:
        if (state == 2)
            goto done;
        state = 5;
    done:
        __atomic_exchange(&state, &(int){ 3 }, &old, __ATOMIC_SEQ_CST);
    }
    return old;
}
int w_find(int x)
{
    job one = { x, 0 }, *job = &one, *last = &one;
    __atomic_exchange(&head, &(struct job *){ job }, &last, __ATOMIC_ACQ_REL);
    int (*old)[2] = &(int[2]){ 0, 0 }, next = 7;
    __atomic_exchange(&row, &(int (*)[2]){ &(int[2]){ x, 1 } }, &old, __ATOMIC_ACQ_REL);
    int kept = last == 0 && head->id == x && old == 0 && (*row)[0] == x && (*row)[1] == 1;
    head = 0;
    row = 0;
    if ((__atomic_exchange(&state, &next, &(int){ 0 }, __ATOMIC_RELEASE), state == 7))
        kept += w_advance(0) == -1 && w_advance(1) == 1 && w_advance(2) == 2 && state == 3;
    return kept == 2;
}
