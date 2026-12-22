#include <assert.h>
#include <stdlib.h>
#define LEANC_REACH(label) __CPROVER_assert(0, "leanc_reach:" label)
int nondet_int(void);
void never_called(void) { LEANC_REACH("in a function main never calls"); }
static void hidden(void) { __CPROVER_HIDE:; LEANC_REACH("reached: hidden function"); }
static void callback(void) { LEANC_REACH("reached: call through a pointer"); }
static int shallow(int n)
{
    if (n <= 0) { LEANC_REACH("reached: recursion base"); return 0; }
    LEANC_REACH("reached: recursion step");
    return 1 + shallow(n - 1);
}
static int endless(int n) { LEANC_REACH("reached: endless recursion body"); return 1 + endless(n - 1); }
int main(void)
{
    int x = nondet_int(), k = nondet_int(), i;
    void (*call)(void) = callback;
    call();
    hidden();
    if (x == 1) { for (i = 0; i < 10; i++) { LEANC_REACH("reached: body of a cut loop"); } LEANC_REACH("after a loop the bound cuts"); }
    if (x == 2) { for (;;) { } LEANC_REACH("after for (;;) {}"); }
    if (x == 3) { while (k > 3) { } LEANC_REACH("reached: after a self-loop left at once"); assert(k <= 3); }
    if (x == 4) { shallow(2); LEANC_REACH("reached: after recursion within the bound"); }
    if (x == 5) { shallow(9); LEANC_REACH("after recursion the bound cuts"); }
    if (x == 6) { endless(9); LEANC_REACH("after endless recursion"); }
    if (x == 7) { abort(); LEANC_REACH("after abort"); }
    if (x == 8) { exit(0); LEANC_REACH("after exit"); }
    if (x == 9) { __CPROVER_assume(0); LEANC_REACH("after a false assumption"); }
    if (x == 10) { assert(x == 11); LEANC_REACH("reached: after a failed assertion"); }
    if (x == 12) { int *p = 0; *p = 3; LEANC_REACH("reached: after a null write"); }
    if (0) { LEANC_REACH("in if (0)"); }
    x > 5 ? (void)(LEANC_REACH("reached: in a conditional expression"), 0) : (void)0;
    if (x == 13) { switch (x) { LEANC_REACH("before the first case"); case 1: LEANC_REACH("in a dead case"); default: LEANC_REACH("reached: default"); } }
    if (x == 14 && x == 15) { LEANC_REACH("twice on one line"); } if (x == 14) { LEANC_REACH("twice on one line"); }
#line 70 "<pseudo>"
    LEANC_REACH("reached: pseudo file");
#line 80 ""
    LEANC_REACH("reached: no file");
    return 0;
}
