# Travel-booking.AI

### TODO

# Travel Booking

## Все переходы LangGraph

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	welcome_agent(welcome_agent)
	route(route)
	clarify(clarify)
	flights(flights)
	hotels(hotels)
	join(join)
	rank(rank)
	review(review)
	answer(answer)
	__end__([<p>__end__</p>]):::last
	__start__ --> welcome_agent;
	clarify --> welcome_agent;
	flights --> join;
	welcome_agent -.-> __end__;
	welcome_agent -.-> route;
	hotels --> join;
	join -.-> answer;
	join -.-> rank;
	rank --> review;
	review -.-> answer;
	review -.-> rank;
	route -.-> __end__;
	route -.-> clarify;
	route -.-> flights;
	route -.-> hotels;
	answer --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```

## Ход диалога

```mermaid
flowchart TD
    n0_0["Запрос 1"]
    n1_0["Агент приветствия"]
    n0_0 --> n1_0
    n2_0["Оркестратор"]
    n1_0 --> n2_0
    n3_0["Поиск перелётов"]
    n2_0 --> n3_0
    style n3_0 fill:#bae6fd,color:#111827
    n3_1["Поиск отелей"]
    n2_0 --> n3_1
    style n3_1 fill:#bae6fd,color:#111827
    n4_0["Проверка пар и бюджета"]
    n3_0 --> n4_0
    n3_1 --> n4_0
    n5_0["Ответ"]
    n4_0 --> n5_0
    n6_0["Нет совпадений"]
    n5_0 --> n6_0
    style n6_0 fill:#bbf7d0,color:#111827
    n7_0["Запрос 2"]
    n6_0 -.-> n7_0
    n8_0["Агент приветствия"]
    n7_0 --> n8_0
    n9_0["Оркестратор"]
    n8_0 --> n9_0
    n10_0["Поиск перелётов"]
    n9_0 --> n10_0
    style n10_0 fill:#bae6fd,color:#111827
    n10_1["Поиск отелей"]
    n9_0 --> n10_1
    style n10_1 fill:#bae6fd,color:#111827
    n11_0["Проверка пар и бюджета"]
    n10_0 --> n11_0
    n10_1 --> n11_0
    n12_0["Ранжирование"]
    n11_0 --> n12_0
    n13_0["Проверка рекомендаций"]
    n12_0 --> n13_0
    n14_0["Ранжирование"]
    n13_0 --> n14_0
    n15_0["Проверка рекомендаций"]
    n14_0 --> n15_0
    n16_0["Ответ"]
    n15_0 --> n16_0
    n17_0["Подборка готова"]
    n16_0 --> n17_0
    style n17_0 fill:#bbf7d0,color:#111827
    n18_0["Запрос 3"]
    n17_0 -.-> n18_0
    n19_0["Агент приветствия"]
    n18_0 --> n19_0
    n20_0["Оркестратор"]
    n19_0 --> n20_0
    n21_0["Поиск перелётов"]
    n20_0 --> n21_0
    style n21_0 fill:#bae6fd,color:#111827
    n21_1["Поиск отелей"]
    n20_0 --> n21_1
    style n21_1 fill:#bae6fd,color:#111827
    n22_0["Проверка пар и бюджета"]
    n21_0 --> n22_0
    n21_1 --> n22_0
    n23_0["Ранжирование"]
    n22_0 --> n23_0
    n24_0["Проверка рекомендаций"]
    n23_0 --> n24_0
    n25_0["Ранжирование"]
    n24_0 --> n25_0
    n26_0["Проверка рекомендаций"]
    n25_0 --> n26_0
    n27_0["Ответ"]
    n26_0 --> n27_0
    n28_0["Подборка готова"]
    n27_0 --> n28_0
    style n28_0 fill:#bbf7d0,color:#111827
    n29_0["Запрос 4"]
    n28_0 -.-> n29_0
    n30_0["Агент приветствия"]
    n29_0 --> n30_0
    n31_0["Оркестратор"]
    n30_0 --> n31_0
    n32_0["Диалог завершён"]
    n31_0 --> n32_0
    style n32_0 fill:#bbf7d0,color:#111827
```
