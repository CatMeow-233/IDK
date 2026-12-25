#include "w.h"
#include <stdlib.h>
int main(void){struct node *n=malloc(sizeof *n); node_drop(&n); return n!=NULL;}
