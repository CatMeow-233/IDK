#include "w.h"
int main(void) { struct page p = {"", "", 3}; return page_title(&p, "a title") != 3; }
