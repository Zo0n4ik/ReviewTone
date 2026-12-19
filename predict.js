function predict(input, model) {
  const text = input.toLowerCase();
  const words = text.match(/[\p{L}\p{N}_]{2,}/gu) || [];
  const terms = words.slice();
  for (let i=1; i<words.length; i++) terms.push(words[i-1]+" "+words[i]);
  const known = terms.filter(t => Object.hasOwn(model.word,t)).length;
  if (!terms.length || known/terms.length < 0.1) return null;

  const letters = Array.from(text.replace(/\s{2,}/gu," "));
  const parts = [];
  for (let n=3; n<=5; n++) {
    for (let i=0; i+n<=letters.length; i++) parts.push(letters.slice(i,i+n).join(""));
  }
  const scores = model.bias.slice();
  function addFeatures(tokens, vocabulary) {
    const counts = new Map();
    for (const t of tokens) {
      if (Object.hasOwn(vocabulary,t)) counts.set(t,(counts.get(t)||0)+1);
    }
    let norm = 0;
    const sums = [0,0,0];
    for (const [term,count] of counts) {
      const row = vocabulary[term];
      const value = (1+Math.log(count))*row[0];
      norm += value*value;
      for (let j=0;j<3;j++) sums[j]+=value*row[j+1];
    }
    if (norm) sums.forEach((s,i)=>scores[i]+=s/Math.sqrt(norm));
  }
  addFeatures(terms,model.word);
  addFeatures(parts,model.char);
  const exp = scores.map(s=>Math.exp(s-Math.max(...scores)));
  const total = exp.reduce((a,b)=>a+b);
  return exp.map(s=>s/total);
}
if (typeof module !== "undefined") module.exports = predict;
