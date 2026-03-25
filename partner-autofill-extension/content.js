window.addEventListener("message", (event) => {
    if (event.data.type !== "AUTOFILL_JOIN_FORM") return;
  
    const data = {
      bizid: "grantjkw",
      bizpwd: "Gr95an02?",
      bizpwd_re: "Gr95an02?",
      biznum: "174-16-02988",
      bizcmpname: "소도 (SODO)",
      bizcmpcdt: "도매 및 소매업",
      bizcmpitem: "전자상거래 소매업",
      bizname: "Kim Grant",
      biztel: "010-2110-9676",
      bizhp: "010-2110-9676",
      bizfax: "",
      bizhomepage: "",
      bizmail: "grantjkw@gmail.com",
      bizmail2: "grantjkw@gmail.com",
      bizmail3: "grantjkw@gmail.com",
      bizaddr2: "A동 31층 아이 324호(송도동, 송도 센트로드)"
    };
  
    Object.entries(data).forEach(([name, value]) => {
      const el = document.querySelector(`[name="${name}"]`);
      if (!el) return;
  
      el.focus();
      el.value = value;
      el.dispatchEvent(new Event("input", { bubbles: true }));
      el.dispatchEvent(new Event("change", { bubbles: true }));
    });
  
    const zip = document.querySelector("#bizzip");
    if (zip) {
      zip.focus();
      alert("우편번호 / 주소는 검색 버튼을 눌러 선택해주세요.");
    }
  });
  